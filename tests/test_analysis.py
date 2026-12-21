"""Synthetic surveys only. No user input files are written."""
import json
import sys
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
from imagery import release_worker
from vectors import Source


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(patch.object(project, "STATE", self.root / "state.json"))
        self.addCleanup(release_worker)
        self.land = Source(path=str(self.root / "plots.shp"))
        with shapefile.Writer(self.land.path, shapeType=5) as writer:
            writer.field("name", "C")
            for x in (89, 89.1):
                writer.poly([[(x, 22), (x, 22.002), (x+.004, 22.002), (x+.004, 22), (x, 22)]])
                writer.record("private")
        self.photo = self.tiff("rgb", np.array([[[2, 0, 2], [2, 2, 2]],
                                                 [[4, 0, 1], [4, 4, 4]],
                                                 [[2, 0, 1], [2, 2, 2]]], dtype="uint8"))
        self.raster = self.tiff("vari", np.array([[[-1, 0, 1], [2, -9999, np.nan]]], dtype="float32"), -9999)

    def tiff(self, name, data, nodata=None):
        path = self.root / (name + ".tif")
        with rasterio.open(path, "w", driver="GTiff", width=3, height=2, count=len(data),
                           dtype=data.dtype, crs=4326, nodata=nodata,
                           transform=from_origin(89, 22.002, .001, .001)) as dst:
            dst.write(data)
        return str(path)

    def test_geotiff_partial_plot_nodata_zero_cache(self):
        options = project.Survey(vari_raster=self.raster, land=self.land, ortho=self.photo)
        analysis = project.Project(options).analysis
        analysis.calculate()
        self.assertFalse(analysis.error)
        plot = analysis.stats["1"]
        self.assertEqual(plot["count"], 4)
        self.assertEqual(plot["coverage"], .5)
        self.assertEqual(plot["minimum"], -1)
        self.assertEqual(plot["maximum"], 2)
        self.assertEqual(plot["mean"], .5)
        self.assertEqual(plot["median"], .5)
        self.assertAlmostEqual(plot["std"], np.sqrt(1.25))
        self.assertEqual(analysis.stats["2"], dict(count=0, coverage=0))
        self.assertEqual(project.Project(options).analysis.stats, analysis.stats)

    def test_window_resampling_and_photo_alignment(self):
        # Higher resolution RGB footprint covers only the left two columns.
        with rasterio.open(self.photo, "r+") as ds:
            ds.transform = from_origin(89, 22.002, .00066666666667, .001)
        analysis = project.Project(project.Survey(vari_raster=self.raster, land=self.land, ortho=self.photo)).analysis
        analysis.calculate()
        self.assertFalse(analysis.error)
        self.assertEqual(analysis.stats["1"]["count"], 3)
        self.assertAlmostEqual(analysis.stats["1"]["mean"], 1 / 3)
        self.assertEqual(analysis.stats["1"]["coverage"], 3 / 8)

    def test_fourth_band_without_alpha_does_not_extend_photo(self):
        photo = self.tiff("extra", np.full((4, 2, 3), 50, dtype="uint8"))
        with rasterio.open(photo, "r+") as ds:
            color = rasterio.enums.ColorInterp
            ds.colorinterp = (color.red, color.green, color.blue, color.undefined)
            ds.transform = from_origin(89, 22.002, .00066666666667, .001)
        analysis = project.Project(project.Survey(vari_raster=self.raster, land=self.land, ortho=photo)).analysis
        analysis.calculate()
        self.assertEqual(analysis.stats["1"]["count"], 3)
        self.assertAlmostEqual(analysis.stats["1"]["mean"], 1 / 3)

    def test_rgb_heatmap_requires_all_bands(self):
        from imagery import EMPTY
        data = np.full((3, 2, 3), 50, dtype="uint8")
        data[2] = 0
        photo = self.tiff("partial", data, nodata=0)
        analysis = project.Project(project.Survey(vari_rgb=True, ortho=photo)).analysis
        tile = exporter.TMS.tile(89.001, 22.001, analysis.maxzoom)
        self.assertEqual(analysis.tile(tile.z, tile.x, tile.y, False, -.2, .6), EMPTY)

    def test_multipoint_filters_each_observation(self):
        path = str(self.root / "samples.shp")
        with shapefile.Writer(path, shapeType=8) as writer:
            writer.field("VARI", "N")
            writer.multipoint([(89.01, 22.001), (89.0015, 22.0015), (89.0005, 22.0015), (89.0025, 22.0015)])
            writer.record(1)
        with rasterio.open(self.photo, "r+") as ds:
            ds.nodata = 0
        survey = project.Project(project.Survey(ortho=self.photo, land=self.land, vari=Source(path=path)))
        layer = survey.manifest["layers"]["vari"]
        self.assertEqual(layer["outside"], 2)
        self.assertEqual([(f["recordId"], f["part"], f["inPlot"]) for f in layer["features"]],
                         [(1, 3, True), (1, 4, True)])
        self.assertEqual(len({link[3] for link in survey.manifest["links"]}), 2)

    def test_rgb_and_bad_sources(self):
        analysis = project.Project(project.Survey(vari_rgb=True, ortho=self.photo, land=self.land)).analysis
        analysis.calculate()
        self.assertFalse(analysis.error)
        self.assertEqual(analysis.stats["1"]["count"], 5)
        self.assertEqual(analysis.stats["1"]["mean"], .3)
        self.assertEqual(analysis.stats["1"]["median"], .5)
        for settings in (dict(vari_rgb=True), dict(vari_raster=self.photo),
                         dict(vari_raster=self.raster, vari=self.land)):
            with self.assertRaises(ValueError):
                project.Project(project.Survey(**settings))

    def test_static_and_archive_exports(self):
        survey = project.Project(project.Survey(vari_raster=self.raster, land=self.land))
        request = exporter.ExportRequest(revision=survey.revision, title="Test", preset="Vercel",
                                         layers={"analysis": exporter.LayerChoice(), "land": exporter.LayerChoice()})
        with self.assertRaisesRegex(ValueError, "Wait"):
            exporter.package(survey, request)
        survey.analysis.calculate()
        with patch.object(exporter, "OUTPUT", self.root / "exports"):
            for preset in ("Vercel", "Standard"):
                request.preset = preset
                cfg = exporter.package(survey, request)
                self.assertNotIn("private", json.dumps(cfg))
                self.assertEqual(cfg["analysis"]["stats"]["1"]["mean"], .5)
                job = exporter.Exporter()
                job.status.update(id=preset, done=0)
                job.run(survey, cfg, preset)
                self.assertEqual(job.status["state"], "done", job.status)
                folder = Path(job.status["path"])
                if preset == "Vercel":
                    self.assertTrue(list((folder / "vari").rglob("*.webp")))
                else:
                    self.assertTrue((folder / "vari.pmtiles").is_file())
        del request.layers["analysis"]
        self.assertNotIn("analysis", exporter.package(survey, request))
