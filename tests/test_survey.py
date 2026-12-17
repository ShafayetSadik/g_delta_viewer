"""Run with .venv/bin/python -m unittest discover -s tests."""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import shapefile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import exporter
from project import Project, Survey
from vectors import Source, link_layers, read_vector


class SurveyTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.land = Source(path=str(self.root / "Farmer's_Land.shp"))
        self.trial = Source(path=str(self.root / "points.shp"))
        with shapefile.Writer(self.land.path, shapeType=5) as writer:
            writer.field("plot", "C")
            writer.field("farmer", "C")
            for x, key in [(89, "001"), (90, "1")]:
                writer.poly([[(x, 22), (x, 23), (x+1, 23), (x+1, 22), (x, 22)]])
                writer.record(key, "কৃষক")
        with shapefile.Writer(self.trial.path, shapeType=1) as writer:
            writer.field("plot", "C")
            writer.field("vari1", "N", 8, 2)
            writer.field("vari2", "N", 8, 2)
            for x, key, value in [(90, "001", 0), (90, "1", -0.4), (89.4, "1", None)]:
                writer.point(x, 22.5)
                writer.record(key, value, 0.51)

    def links(self):
        return link_layers(read_vector(self.land, "land"), read_vector(self.trial, "trial"))

    def test_shared_edge_coincident_points_and_conflicting_keys(self):
        self.assertEqual(len(self.links()), 5)
        self.land.key = self.trial.key = "plot"
        self.assertEqual(self.links(), [
            ["land", 1, "trial", 1, "ID"],
            ["land", 2, "trial", 2, "ID"],
            ["land", 2, "trial", 3, "ID · location differs"],
        ])

    def test_deleted_slot_never_shifts_later_values(self):
        dbf = Path(self.trial.path).with_suffix(".dbf")
        with dbf.open("r+b") as stream:
            stream.seek(8)
            offset = int.from_bytes(stream.read(2), "little")
            stream.seek(offset)
            stream.write(b"*")
        Path(self.trial.path).with_suffix(".shx").unlink()
        layer = read_vector(self.trial, "trial")
        self.assertEqual([f["id"] for f in layer["features"]], [2, 3])
        self.assertEqual(layer["features"][0]["attrs"]["vari1"], "-0.4")
        self.assertIsNone(layer["features"][1]["attrs"]["vari1"])
        dbf.unlink()
        layer = read_vector(self.trial, "trial")
        self.assertEqual(len(layer["features"]), 3)
        self.assertEqual(layer["fields"], [])

    def test_mismatched_dbf(self):
        dbf = Path(self.trial.path).with_suffix(".dbf")
        dbf.write_bytes(Path(self.land.path).with_suffix(".dbf").read_bytes())
        layer = read_vector(self.trial, "trial")
        self.assertFalse(layer["fields"])
        self.assertIn("attributes skipped", " ".join(layer["warnings"]))

    def test_export_keeps_both_metrics_and_removes_private_field(self):
        survey = Project(Survey(land=self.land, trial=self.trial))
        choices = dict(land=exporter.LayerChoice(fields=["plot"]),
                       trial=exporter.LayerChoice(fields=["vari1", "vari2"]))
        req = exporter.ExportRequest(revision=survey.revision, title="Trial", layers=choices, preset="Full")
        manifest = exporter.package(survey, req)
        self.assertNotIn("কৃষক", json.dumps(manifest, ensure_ascii=False))
        self.assertEqual(manifest["layers"]["trial"]["features"][0]["attrs"],
                         {"vari1": "0.0", "vari2": "0.51"})
        self.assertEqual(survey.manifest["layers"]["land"]["features"][0]["attrs"]["farmer"], "কৃষক")
        with patch.object(exporter, "OUTPUT", self.root / "exports"):
            job = exporter.Exporter()
            job.status = {"id": "cancelled-test", "state": "running"}
            job.stop.set()
            job.run(survey, manifest, req.preset)
            self.assertEqual(job.status["state"], "cancelled")
            self.assertEqual(list(exporter.OUTPUT.iterdir()), [])
