"""Corruption, recovery and end-to-end export checks. Run with the suite in test_survey.py."""
import json
import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
import rasterio
import shapefile
from rasterio.transform import from_origin

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
import exporter
import project
from imagery import Image, release_worker
from pmtiles.reader import MmapSource, Reader as Archive, all_tiles
from vectors import Source, read_vector


def small_photo(path):
    # 512 px RGB at roughly 30 cm with a white margin and one interior white roof.
    rgb = np.full((3, 512, 512), 255, "uint8")
    rgb[:, 40:472, 40:472] = np.array([70, 120, 60], "uint8")[:, None, None]
    rgb[:, 200:240, 200:240] = 255
    profile = dict(driver="GTiff", width=512, height=512, count=3, dtype="uint8", crs="EPSG:4326",
                   transform=from_origin(89.47, 22.672, 2.7e-6, 2.7e-6), tiled=True, blockxsize=256, blockysize=256)
    with rasterio.open(path, "w", **profile) as ds:
        ds.write(rgb)
        ds.build_overviews([2, 4])


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.points = self.root / "points.shp"
        with shapefile.Writer(str(self.points), shapeType=1) as writer:
            writer.field("plot", "C")
            writer.field("owner", "C")
            writer.field("vari1", "N", 8, 3)
            writer.point(89.4706, 22.6715)
            writer.record("A-01", "private name", 0.123)
            writer.point(float("nan"), 22.5)
            writer.record("A-02", "x", 0.2)
            writer.null()
            writer.record("A-03", "y", 0.3)
            writer.point(89.4708, 22.6713)
            writer.record("A-04", "z", -0.05)

    def test_invalid_records_are_listed_and_never_shift_values(self):
        layer = read_vector(Source(path=str(self.points), dbf=str(self.points.with_suffix(".dbf"))), "trial")
        self.assertEqual([(f["id"], f["attrs"]["plot"]) for f in layer["features"]], [(1, "A-01"), (4, "A-04")])
        self.assertIn("2 empty, deleted or invalid records skipped · #2, #3", layer["warnings"])

    def test_truncated_and_projected_inputs_fail_clearly(self):
        data = self.points.read_bytes()
        self.points.write_bytes(data[:-6])
        with self.assertRaisesRegex(ValueError, "length mismatch"):
            read_vector(Source(path=str(self.points), dbf=str(self.points.with_suffix(".dbf"))), "trial")
        with shapefile.Writer(str(self.root / "utm.shp"), shapeType=1) as writer:
            writer.field("id", "C")
            writer.point(745000, 2509000)
            writer.record("1")
        with self.assertRaisesRegex(ValueError, "Check CRS"):
            read_vector(Source(path=str(self.root / "utm.shp")), "trial")
        utm = read_vector(Source(path=str(self.root / "utm.shp"), crs="EPSG:32645"), "trial")
        self.assertAlmostEqual(utm["features"][0]["geometry"]["coordinates"][1], 22.6704, places=3)

    def test_wrong_encoding_rejects_selected_table(self):
        path = self.root / "latin.shp"
        with shapefile.Writer(str(path), shapeType=1, encoding="cp1252") as writer:
            writer.field("name", "C")
            writer.point(89.47, 22.67)
            writer.record("Café")
        source = Source(path=str(path), dbf=str(path.with_suffix(".dbf")))
        with self.assertRaisesRegex(ValueError, "Check selected DBF and encoding"):
            read_vector(source, "trial")
        source.encoding = "1252"
        layer = read_vector(source, "trial")
        self.assertEqual(layer["features"][0]["attrs"], {"name": "Café"})

    def test_changed_sidecar_blocks_export(self):
        survey = project.Project(project.Survey(trial=Source(path=str(self.points), dbf=str(self.points.with_suffix(".dbf")))))
        time.sleep(0.01)
        dbf = self.points.with_suffix(".dbf")
        dbf.write_bytes(dbf.read_bytes())
        with self.assertRaisesRegex(ValueError, "Survey files changed"):
            survey.check()

    def test_farmer_info_needs_plot_boundaries(self):
        import server
        survey = project.Survey(trial=Source(path=str(self.points)))
        with patch.object(project, "STATE", self.root / "surveys"), patch.object(server, "current", None):
            with self.assertRaises(server.HTTPException) as caught:
                server.open_project(survey)
            self.assertIn("Add farmer boundaries", caught.exception.detail)
            self.assertFalse((self.root / "surveys").exists())

    def test_surveys_autosave_and_start_closed(self):
        import server
        plots = self.root / "plots.shp"
        with shapefile.Writer(str(plots), shapeType=5) as writer:
            writer.field("id", "N")
            writer.poly([[[89.470, 22.671], [89.470, 22.672], [89.471, 22.672], [89.471, 22.671], [89.470, 22.671]]])
            writer.record(1)
        survey = project.Survey(title="Field A", land=Source(path=str(plots)), trial=Source(path=str(self.points)))
        with patch.object(project, "STATE", self.root / "surveys"), patch.object(project, "DATA", self.root), \
                patch.object(server, "current", None), patch.object(server, "current_id", ""):
            self.assertEqual(server.config(), {"local": True})
            self.assertEqual(server.surveys(), {"surveys": [], "active": ""})
            opened = server.open_project(survey)
            self.assertEqual(server.config()["revision"], opened["revision"])
            listed = server.surveys()
            self.assertEqual(listed["active"], opened["id"])
            self.assertEqual([(e["title"], e["files"]) for e in listed["surveys"]], [("Field A", ["plots.shp", "points.shp"])])
            self.assertEqual(server.survey_options(opened["id"])["options"], survey)

            edited = survey.model_copy(update={"title": "Field B"})
            self.assertEqual(server.open_project(edited, opened["id"])["id"], opened["id"])
            self.assertEqual([e["title"] for e in server.surveys()["surveys"]], ["Field B"])
            second = server.open_project(survey)["id"]
            self.assertEqual(len(server.surveys()["surveys"]), 2)

            server.current = None
            self.assertEqual(server.open_saved(second)["id"], second)
            server.forget(opened["id"])
            self.assertEqual([e["id"] for e in server.surveys()["surveys"]], [second])
            self.assertTrue(self.points.exists())
            for bad in ("../x", "nope"):
                with self.assertRaises(server.HTTPException):
                    server.open_saved(bad)

    def test_failed_open_is_not_saved(self):
        import server
        with patch.object(project, "STATE", self.root / "surveys"), patch.object(project, "DATA", self.root), \
                patch.object(server, "current", None), patch.object(server, "current_id", ""):
            with self.assertRaises(server.HTTPException):
                server.open_project(project.Survey(trial=Source(path=str(self.root / "missing.shp"))))
            self.assertEqual(server.surveys()["surveys"], [])

    def test_interrupted_export_is_cleaned_unless_still_running(self):
        output = self.root / "exports"
        stale = output / ".partial-stale"
        busy = output / ".partial-busy"
        finished = output / "survey-standard-1234"
        for folder in (stale, busy, finished):
            folder.mkdir(parents=True)
            (folder / "config.json").write_text("{}")
        (output / ".partial-orphan.lock").write_text("")
        with patch.object(exporter, "OUTPUT", output):
            running = exporter.hold(output / ".partial-busy.lock")
            try:
                job = exporter.Exporter()
            finally:
                exporter.release(running)
        self.assertEqual(job.status["state"], "interrupted")
        self.assertEqual(sorted(p.name for p in output.iterdir()), [".partial-busy", "survey-standard-1234"])
        with patch.object(exporter, "OUTPUT", output):
            self.assertEqual(exporter.Exporter().status["state"], "interrupted")
            self.assertEqual(exporter.Exporter().status["state"], "idle")
        self.assertEqual([p.name for p in output.iterdir()], ["survey-standard-1234"])

    def test_vari_uses_visible_pixels_and_retains_source_ids(self):
        photo = self.root / "photo.tif"
        small_photo(photo)
        self.addCleanup(release_worker)
        vari = self.root / "analysis.shp"
        with shapefile.Writer(str(vari), shapeType=1) as writer:
            writer.field("vari1", "N", 8, 3)
            for lon, lat, value in [(89.46, 22.671, 0.1), (89.47001, 22.6715, 0.2),
                                    (89.4706, 22.6714, 0), (89.4708, 22.6713, -0.1)]:
                writer.point(lon, lat)
                writer.record(value)
        survey = project.Survey(ortho=str(photo), mask=True, vari=Source(path=str(vari), dbf=str(vari.with_suffix(".dbf"))))
        current = project.Project(survey)
        layer = current.manifest["layers"]["vari"]
        self.assertEqual(layer["outside"], 2)
        self.assertEqual([f["id"] for f in layer["features"]], [3, 4])
        request = exporter.ExportRequest(revision=current.revision, title="VARI", preset="Standard",
                                         layers={"vari": exporter.LayerChoice(fields=["vari1"])})
        exported = exporter.package(current, request)["layers"]["vari"]
        self.assertEqual([f["id"] for f in exported["features"]], [3, 4])
        survey.mask = False
        self.assertEqual(len(project.Project(survey).manifest["layers"]["vari"]["features"]), 3)
        survey.ortho = ""
        self.assertEqual(len(project.Project(survey).manifest["layers"]["vari"]["features"]), 4)

    def test_full_export_with_imagery(self):
        photo = self.root / "photo.tif"
        small_photo(photo)
        image = Image(str(photo), True)
        self.addCleanup(release_worker)
        # The margin is transparent, the interior white roof is kept.
        _, alpha = image._read(image.reader(), 19, *self.tile_for(image, 89.4705, 22.6715, 19), 256)
        self.assertTrue(alpha.any() and not alpha.all())
        survey = project.Project(project.Survey(title="Field ক", ortho=str(photo), mask=True,
                                                trial=Source(path=str(self.points), dbf=str(self.points.with_suffix(".dbf")), key="plot")))
        choices = {"ortho": exporter.LayerChoice(), "trial": exporter.LayerChoice(fields=["plot", "vari1"], visible=False)}
        request = exporter.ExportRequest(revision=survey.revision, title="Field ক", preset="Standard", layers=choices)
        output = self.root / "exports"
        with patch.object(exporter, "OUTPUT", output):
            job = exporter.Exporter()
            job.start(survey, request)
            for _ in range(600):
                if job.status["state"] != "running":
                    break
                time.sleep(0.05)
        self.assertEqual(job.status["state"], "done", job.status.get("error"))
        folder = Path(job.status["path"])
        self.assertEqual([p.name for p in output.iterdir()], [folder.name])
        self.assertTrue((folder / "index.html").is_file() and (folder / "vendor" / "maplibre-gl.js").is_file())
        cfg = json.loads((folder / "config.json").read_text(encoding="utf-8"))
        self.assertFalse(cfg["local"])
        self.assertEqual(cfg["defaults"]["trial"]["visible"], False)
        bundle = b"".join(p.read_bytes() for p in folder.rglob("*") if p.is_file())
        self.assertNotIn(b"private name", bundle)
        self.assertNotIn(str(self.root).encode(), bundle)
        with (folder / "ortho.pmtiles").open("rb") as stream:
            archive = Archive(MmapSource(stream))
            tiles = list(all_tiles(archive.get_bytes))
            self.assertEqual(archive.header()["max_zoom"], image.maxzoom)
        self.assertTrue(tiles and all(data[:4] == b"RIFF" and data[8:12] == b"WEBP" for _, data in tiles))

    @staticmethod
    def tile_for(image, lon, lat, z):
        tile = exporter.TMS.tile(lon, lat, z)
        return tile.x, tile.y


if __name__ == "__main__":
    unittest.main()
