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
        self.land.dbf = str(Path(self.land.path).with_suffix(".dbf"))
        self.trial.dbf = str(Path(self.trial.path).with_suffix(".dbf"))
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
        self.trial.dbf = ""
        layer = read_vector(self.trial, "trial")
        self.assertEqual(len(layer["features"]), 3)
        self.assertEqual(layer["fields"], [])

    def test_selected_dbf_and_geometry_only(self):
        table = self.root / "readings.dbf"
        Path(self.trial.path).with_suffix(".dbf").rename(table)
        self.trial.dbf = str(table)
        survey = Project(Survey(trial=self.trial))
        self.assertIn(str(table), survey.files)
        self.assertIn("vari1", survey.manifest["layers"]["trial"]["fields"])
        self.trial.dbf = str(Path(self.land.path).with_suffix(".dbf"))
        with self.assertRaisesRegex(ValueError, "2 rows for 3 shapes"):
            Project(Survey(trial=self.trial))
        self.land.dbf = ""
        self.assertEqual(read_vector(self.land, "land")["fields"], [])

    def test_mismatched_dbf(self):
        dbf = Path(self.trial.path).with_suffix(".dbf")
        dbf.write_bytes(Path(self.land.path).with_suffix(".dbf").read_bytes())
        with self.assertRaisesRegex(ValueError, "rows for 3 shapes"):
            read_vector(self.trial, "trial")

    def test_only_selected_files_are_read(self):
        path = Path(self.trial.path)
        path.with_suffix(".prj").write_text("invalid projection")
        path.with_suffix(".cpg").write_text("invalid encoding")
        src = Source(path=str(path))
        survey = Project(Survey(trial=src))
        self.assertEqual(list(survey.files), [str(path)])
        self.assertEqual(survey.manifest["layers"]["trial"]["fields"], [])
        src.dbf = self.trial.dbf
        self.assertIn("plot", read_vector(src, "trial")["fields"])
        from pyproj import CRS
        prj, cpg = self.root / "coords.prj", self.root / "text.cpg"
        prj.write_text(CRS.from_epsg(4326).to_wkt())
        cpg.write_text("UTF-8")
        src.prj, src.cpg = str(prj), str(cpg)
        survey = Project(Survey(trial=src))
        self.assertEqual(set(survey.files), {str(path), src.dbf, src.prj, src.cpg})

    def test_vercel_farmers_are_linked_only_without_location(self):
        survey = Project(Survey(land=self.land, trial=self.trial))
        source = survey.manifest["layers"]["trial"]
        self.assertFalse(source["polygon"])
        kept = source["features"][0]["id"]
        survey.manifest["links"] = [link for link in survey.manifest["links"] if link[3] == kept]
        self.assertTrue(survey.manifest["links"])
        choices = {"land": exporter.LayerChoice(), "trial": exporter.LayerChoice(fields=["vari1"])}
        req = exporter.ExportRequest(revision=survey.revision, title="Public", layers=choices, preset="Vercel")
        layer = exporter.package(survey, req)["layers"]["trial"]
        self.assertEqual([f["id"] for f in layer["features"]], [kept])
        self.assertEqual((layer["bounds"], layer["features"][0]["geometry"], layer["features"][0]["bounds"]),
                         (None, None, None))
        self.assertEqual(list(layer["features"][0]["attrs"]), ["vari1"])
        self.assertIsNotNone(source["features"][0]["geometry"])

    def test_vercel_drops_farmers_linked_only_to_observations(self):
        path = str(self.root / "observations.shp")
        with shapefile.Writer(path, shapeType=1) as writer:
            writer.field("VARI", "N")
            writer.point(90, 22.5)
            writer.record(1)
        survey = Project(Survey(trial=self.trial, vari=Source(path=path)))
        self.assertTrue(survey.manifest["links"])
        choices = {"vari": exporter.LayerChoice(), "trial": exporter.LayerChoice(fields=["plot"])}
        req = exporter.ExportRequest(revision=survey.revision, title="Public", layers=choices, preset="Vercel")
        manifest = exporter.package(survey, req)
        self.assertEqual(manifest["layers"]["trial"]["features"], [])
        self.assertEqual(manifest["links"], [])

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
