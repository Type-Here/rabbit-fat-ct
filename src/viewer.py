# Created by Type-Here - viewer.py
# Interactive viewer (pyqtgraph + PyQt6): scroll the slices, pick cranial/caudal, draw the body polygon,
# save the ROI JSON read by main.py. No computation here: masks and counts stay in roi.py / fat.py / total.py.
#
import html
import os.path
import sys

#  - pg.setConfigOptions(imageAxisOrder='row-major') va chiamato prima di creare i widget, altrimenti l'immagine appare trasposta.
#   - pg.ImageView con un array 3D usa il primo asse come "tempo": la barra in basso diventa lo slider delle slice. Le chiamate utili sono setImage(vol, levels=(-250, 400), autoLevels=False), currentIndex, setCurrentIndex e il
#     segnale sigTimeChanged.
#   - pg.PolyLineROI(punti, closed=True): i vertici vanno letti con roi.mapToItem(imv.getImageItem(), h.pos()), non con le coordinate locali, che cambiano quando trascini il poligono.
#   - Convenzione dei pixel: pyqtgraph usa la stessa di ImageJ (il pixel occupa [j, j+1)). Quindi l'offset di 0,5 vale anche per i JSON del viewer, senza conversioni.

import pyqtgraph as pg
from pyqtgraph.Qt import QtWidgets, QtGui, QtCore
import argparse

from analysis import run_analysis, format_result
from utils import load_config, save_csv
from dicom_io import load_dicom_files
import roi as roi_io  # ROI dataclass + JSON read/write/validate ("roi" alone would clash with local variables)


def dicom_dir_choice_dialog(parent=None, start_dir=""):
    """Folder chosen by the user, "" if canceled."""
    return QtWidgets.QFileDialog.getExistingDirectory(parent, "Open DICOMs Folder", start_dir)


# Marker colors, used for buttons, timeline lines and labels
CRANIAL_COLOR = "#1f9bff"  # blue
CAUDAL_COLOR = "#ff8c1a"   # orange
POLYGON_COLOR = "#39d353"  # green
def button_style(color):
    """Bold colored text, gray when disabled (a plain "color: ..." would stay colored when disabled too)."""
    return f"QPushButton {{ color: {color}; font-weight: bold; }} QPushButton:disabled {{ color: gray; }}"


MIN_SLICES = 3           # same rule as fat.count_3d / roi.validate_roi (end - start >= 2)
MAX_POLYGON_POINTS = 10   # drawing closes automatically at this many vertices
CLOSE_RADIUS_PX = 10      # click within this many SCREEN pixels of the first vertex to close (zoom independent)


class LimitedPolyLineROI(pg.PolyLineROI):
    """Closed PolyLineROI that refuses new vertices beyond max_points.
    (In PolyLineROI clicking on a segment adds a vertex; removing below 3 is already blocked by pyqtgraph.)"""

    def __init__(self, positions, max_points, **kwargs):
        self.max_points = max_points
        super().__init__(positions, closed=True, **kwargs)

    def segmentClicked(self, segment, ev=None, pos=None):
        if len(self.handles) >= self.max_points:
            return  # ignore the click: limit reached
        super().segmentClicked(segment, ev=ev, pos=pos)


WHEEL_STEP = 120  # wheel "angle" per slice: 120 = one notch of a mouse wheel; lower = faster on a touchpad


class SliceWheelViewBox(pg.ViewBox):
    """ViewBox where the wheel (or two-finger touchpad scroll) changes slice; Ctrl + wheel zooms as usual."""

    sigSliceStep = QtCore.Signal(int)  # +1 = next slice, -1 = previous slice

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._wheel_acc = 0  # touchpads send many small deltas: accumulate them until one full step

    def wheelEvent(self, ev, axis=None):
        if ev.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
            super().wheelEvent(ev, axis)  # standard pyqtgraph zoom around the mouse
            return
        if ev.orientation() != QtCore.Qt.Orientation.Vertical:
            ev.ignore()  # horizontal touchpad swipe: do nothing
            return
        self._wheel_acc += ev.delta()
        while abs(self._wheel_acc) >= WHEEL_STEP:
            step = -1 if self._wheel_acc > 0 else 1  # scroll down = next slice, like ImageJ
            self._wheel_acc += step * WHEEL_STEP
            self.sigSliceStep.emit(step)
        ev.accept()


class AnalysisDialog(QtWidgets.QDialog):
    """Modal dialog: shows the current step while run_analysis works, then the result (or the error)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Run analysis")
        self.setModal(True)  # blocks the viewer while open
        self.status = QtWidgets.QLabel("Starting...")
        # Let the user select / copy the numbers
        self.status.setTextInteractionFlags(pg.QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 0)  # min == max == 0: "busy" animation (we do not know the % of each step)
        self.close_btn = QtWidgets.QPushButton("Close")
        self.close_btn.setEnabled(False)  # enabled when finished
        self.close_btn.clicked.connect(self.accept)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addWidget(self.bar)
        layout.addWidget(self.close_btn, alignment=pg.QtCore.Qt.AlignmentFlag.AlignRight)
        self.resize(560, 180)

    def set_step(self, message):
        """Passed to run_analysis as `progress`."""
        self.status.setText(message)
        # The computation runs in this same (GUI) thread: without this the window would not repaint until the end
        QtWidgets.QApplication.processEvents()

    def show_result(self, text, ok=True):
        self.bar.hide()
        color, title = (POLYGON_COLOR, "Success") if ok else ("red", "Error")
        # <pre> keeps the alignment of format_result (monospace font); escape so "<", "&" are shown as text
        self.status.setText(f'<b style="color:{color}">{title}</b><pre>{html.escape(text)}</pre>')
        self.close_btn.setEnabled(True)
        self.adjustSize()


class RoiViewer(QtWidgets.QMainWindow):
    """Main window: menu bar + slice viewer + controls. Holds the ROI state (cranial/caudal slice index)."""

    def __init__(self, config, out_dir=None):
        super().__init__()
        # The CT: None until one is opened (see set_volume)
        self.volume = None
        self.spacing = (1.0, 1.0, 1.0)  # voxel size (z, y, x) in mm, for the volumes in run_analysis
        self.patient_id = ""
        self.n_slices = 0
        self.dicom_dir = None
        self.config = config          # from utils.load_config: mask value / polygon offset go into the ROI
        self.out_dir_arg = out_dir    # --out from the command line; None = use the DICOM folder
        self.out_dir = out_dir or ""  # default folder for the save dialogs
        self.roi_path = None          # last saved / loaded JSON (used later by the compute button)
        self.cranial = None  # 0-based slice index, None = not set yet
        self.caudal = None

        # Image viewer, with our ViewBox: wheel = change slice, Ctrl + wheel = zoom
        view = SliceWheelViewBox()
        view.sigSliceStep.connect(self.step_slice)
        self.imv = pg.ImageView(view=view)  # empty until set_volume
        self.imv.getView().setAspectLocked(True)
        self.imv.ui.roiBtn.hide()
        self.imv.ui.menuBtn.hide()

        # Status line under the image
        self.slice_label = QtWidgets.QLabel()

        # Buttons: mark the current slice as cranial / caudal (text colored like their marker)
        self.cranial_btn = QtWidgets.QPushButton("Set cranial (C)")
        self.caudal_btn = QtWidgets.QPushButton("Set caudal (V)")
        self.cranial_btn.setStyleSheet(button_style(CRANIAL_COLOR))
        self.caudal_btn.setStyleSheet(button_style(CAUDAL_COLOR))
        self.cranial_btn.clicked.connect(self.set_cranial)
        self.caudal_btn.clicked.connect(self.set_caudal)
        self.range_label = QtWidgets.QLabel()

        # Vertical lines on the slice timeline (bottom bar), hidden until a slice is chosen
        self.cranial_line = self._make_marker(CRANIAL_COLOR)
        self.caudal_line = self._make_marker(CAUDAL_COLOR)

        # Body polygon: one polygon for all slices (like the ImageJ selection).
        # Drawn by clicking vertices (see start_drawing / on_scene_click), then editable.
        self.polygon_roi = None    # LimitedPolyLineROI once the drawing is closed
        self.drawing = False       # True while the user is clicking vertices
        self._previous_polygon = []  # polygon before the current drawing, restored by Esc
        self.draw_points = []      # vertices clicked so far, image pixel coordinates
        # Preview of the polygon being drawn: dots + open line
        self.draw_preview = pg.PlotDataItem(pen=pg.mkPen(POLYGON_COLOR, width=2, style=pg.QtCore.Qt.PenStyle.DashLine),
                                            symbol="o", symbolSize=8, symbolBrush=POLYGON_COLOR)
        self.imv.getView().addItem(self.draw_preview)
        self.draw_btn = QtWidgets.QPushButton("Draw polygon (P)")
        self.draw_btn.setStyleSheet(button_style(POLYGON_COLOR))
        self.draw_btn.clicked.connect(self.start_drawing)
        self.polygon_label = QtWidgets.QLabel()
        # Every mouse click on the image area arrives here (we use it only while drawing)
        self.imv.scene.sigMouseClicked.connect(self.on_scene_click)

        # Layout: image on top, then slice label, then a horizontal row of buttons.
        # A QMainWindow cannot take a layout directly: everything goes in a "central widget".
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        layout = QtWidgets.QVBoxLayout(central)
        layout.addWidget(self.imv)
        layout.addWidget(self.slice_label)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addWidget(self.cranial_btn)
        buttons.addWidget(self.caudal_btn)
        buttons.addWidget(self.range_label)
        buttons.addStretch()  # push everything to the left
        layout.addLayout(buttons)
        polygon_row = QtWidgets.QHBoxLayout()
        polygon_row.addWidget(self.draw_btn)
        polygon_row.addWidget(self.polygon_label)
        polygon_row.addStretch()
        layout.addLayout(polygon_row)

        # Save / load the ROI JSON (the file read by main.py)
        self.save_btn = QtWidgets.QPushButton("Save ROI")
        self.load_btn = QtWidgets.QPushButton("Load ROI")
        self.save_btn.clicked.connect(self.save_roi_dialog)
        self.load_btn.clicked.connect(self.load_roi_dialog)
        self.file_label = QtWidgets.QLabel("ROI file: not saved")
        file_row = QtWidgets.QHBoxLayout()
        file_row.addWidget(self.save_btn)
        file_row.addWidget(self.load_btn)
        file_row.addWidget(self.file_label)
        file_row.addStretch()
        layout.addLayout(file_row)

        # Run the computation on the current selection; visible only when the ROI is complete and valid
        self.run_btn = QtWidgets.QPushButton("Run analysis (R)")
        self.run_btn.setStyleSheet("font-weight: bold; padding: 4px 16px;")
        self.run_btn.clicked.connect(self.run_analysis_dialog)
        self.run_btn.hide()
        self.help_btn = QtWidgets.QPushButton("Shortcuts (H)")
        self.help_btn.clicked.connect(self.show_help)
        run_row = QtWidgets.QHBoxLayout()
        run_row.addWidget(self.help_btn)
        run_row.addStretch()
        run_row.addWidget(self.run_btn)
        layout.addLayout(run_row)

        # Everything that needs a CT: disabled until one is opened (see enable_ct_controls).
        # Buttons, shortcuts and menu items all have setEnabled, so one list is enough.
        self.ct_controls = [self.cranial_btn, self.caudal_btn, self.draw_btn, self.save_btn, self.load_btn]

        # Keyboard shortcuts (active anywhere in the window)
        for key, slot in (("C", self.set_cranial), ("V", self.set_caudal), ("P", self.start_drawing),
                          ("R", self.run_analysis_dialog), ("Esc", self.cancel_drawing)):
            self.ct_controls.append(QtGui.QShortcut(QtGui.QKeySequence(key), self, activated=slot))
        for key in ("H", "F1"):  # help works also without a CT
            QtGui.QShortcut(QtGui.QKeySequence(key), self, activated=self.show_help)

        self._make_menu()
        self.enable_ct_controls(False)

        # Update the label every time the slice changes (slider, mouse wheel, arrow keys)
        self.imv.sigTimeChanged.connect(self.update_slice_label)
        self.update_slice_label()
        self.update_range_label()
        self.update_polygon_label()

    def _make_menu(self):
        """Menu bar: File (ROI files, quit) and Help."""
        def add(menu, text, slot, shortcut=None):
            action = menu.addAction(text)
            action.triggered.connect(slot)
            if shortcut:
                action.setShortcut(QtGui.QKeySequence(shortcut))
            return action

        file_menu = self.menuBar().addMenu("&File")
        add(file_menu, "Open DICOM folder...", self.open_dicom_dialog, "Ctrl+O")
        file_menu.addSeparator()
        self.ct_controls.append(add(file_menu, "Load ROI...", self.load_roi_dialog))
        self.ct_controls.append(add(file_menu, "Save ROI...", self.save_roi_dialog, "Ctrl+S"))
        file_menu.addSeparator()
        add(file_menu, "Quit", self.close, "Ctrl+Q")

        help_menu = self.menuBar().addMenu("&Help")
        add(help_menu, "Shortcuts", self.show_help)

    # --- Open a CT ---

    def enable_ct_controls(self, enabled):
        for control in self.ct_controls:
            control.setEnabled(enabled)

    def step_slice(self, step):
        """Mouse wheel: previous / next slice. jumpFrames clips to the first/last slice."""
        if self.volume is None:
            return  # no image: jumpFrames would fail
        self.imv.jumpFrames(step)

    def open_dicom_dialog(self):
        path = dicom_dir_choice_dialog(self, self.dicom_dir or "")
        if path:
            self.load_dicom(path)

    def load_dicom(self, path):
        """Load a DICOM folder and show it. False if it could not be loaded (the error is already shown)."""
        dicoms = load_with_feedback(path)
        if dicoms is None:
            return False
        self.set_volume(dicoms, path)
        return True

    def set_volume(self, dicoms, dicom_dir):
        """Show a new CT (dict from load_dicom_files) and clear the selection made on the previous one."""
        self.volume = dicoms['volume']
        self.spacing = dicoms['spacing']
        self.patient_id = dicoms['patient_id']
        self.n_slices = self.volume.shape[0]
        self.dicom_dir = dicom_dir
        self.out_dir = self.out_dir_arg or dicom_dir

        # Clear the selection: slices, polygon (also one being drawn), ROI file
        self.cranial = None
        self.caudal = None
        self.cranial_line.hide()
        self.caudal_line.hide()
        self.drawing = False
        self.draw_points = []
        self._previous_polygon = []
        self.draw_preview.setData([], [])
        if self.polygon_roi is not None:
            self.imv.getView().removeItem(self.polygon_roi)
            self.polygon_roi = None
        self.roi_path = None
        self.file_label.setText("ROI file: not saved")

        # setImage goes back to slice 0 and fits the view to the new image size
        self.imv.setImage(self.volume, autoLevels=False, levels=(-250, 400))
        self.setWindowTitle(f"{APP_NAME} - {dicom_dir}")
        self.enable_ct_controls(True)
        self.update_slice_label()
        self.update_range_label()
        self.update_polygon_label()

    def _make_marker(self, color):
        """Create a hidden vertical line on the timeline plot; x = slice index."""
        line = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen(color, width=2))
        line.hide()
        self.imv.ui.roiPlot.addItem(line)
        return line

    def update_slice_label(self, *args):
        # sigTimeChanged passes (index, time): we ignore them and read currentIndex directly
        if self.volume is None:
            self.slice_label.setText("No CT loaded: File → Open DICOM folder (Ctrl+O)")
            return
        i = self.imv.currentIndex
        text = f"Slice {i} / {self.n_slices - 1}   (ImageJ: {i + 1})"
        # Colored tag when the current slice is one of the selected ones
        if i == self.cranial:
            text += f'   <b style="color:{CRANIAL_COLOR}">◀ CRANIAL</b>'
        if i == self.caudal:
            text += f'   <b style="color:{CAUDAL_COLOR}">◀ CAUDAL</b>'
        self.slice_label.setText(text)

    def set_cranial(self):
        self.cranial = self.imv.currentIndex
        self.cranial_line.setValue(self.cranial)
        self.cranial_line.show()
        self.update_slice_label()
        self.update_range_label()

    def set_caudal(self):
        self.caudal = self.imv.currentIndex
        self.caudal_line.setValue(self.caudal)
        self.caudal_line.show()
        self.update_slice_label()
        self.update_range_label()

    def update_range_label(self):
        """Show the chosen slices and whether the range is valid for count_3d."""
        def fmt(idx):
            return "not set" if idx is None else f"{idx} (ImageJ {idx + 1})"
        text = (f'<span style="color:{CRANIAL_COLOR}">Cranial: {fmt(self.cranial)}</span>'
                f'   <span style="color:{CAUDAL_COLOR}">Caudal: {fmt(self.caudal)}</span>')
        if self.cranial is not None and self.caudal is not None:
            n = abs(self.caudal - self.cranial) + 1  # both ends included
            if n < MIN_SLICES:
                text += f'   <b style="color:red">only {n} slices, need at least {MIN_SLICES}</b>'
            else:
                text += f"   ({n} slices)"
        self.range_label.setText(text)
        self.refresh_run_button()

    def get_polygon(self):
        """
        Polygon vertices in IMAGE pixel coordinates [(x, y), ...], x = column, y = row.
        Same convention as ImageJ (pixel j spans [j, j+1)), clipped to the image border [0, cols] x [0, rows].
        """
        if self.polygon_roi is None:
            return []
        img = self.imv.getImageItem()
        rows, cols = self.volume.shape[1:]
        points = []
        for handle in self.polygon_roi.getHandles():
            # handle.pos() is relative to the ROI (changes meaning if the whole ROI is dragged):
            # map it into the image item's coordinate system, which is pixel coordinates
            p = self.polygon_roi.mapToItem(img, handle.pos())
            # Round to whole pixels like ImageJ: the screen <-> image mapping leaves float noise
            # (e.g. 138.00000000000003) that can flip pixels lying exactly on an edge of the polygon.
            x = min(max(round(p.x()), 0), cols)
            y = min(max(round(p.y()), 0), rows)
            points.append((x, y))
        return points

    def update_polygon_label(self, *args):
        self.refresh_run_button()  # every polygon change passes from here
        if self.drawing:
            n = len(self.draw_points)
            hint = "click the first vertex to close" if n >= 3 else "click to add vertices"
            self.polygon_label.setText(
                f'<span style="color:{POLYGON_COLOR}">Drawing: {n} / {MAX_POLYGON_POINTS} vertices</span>   ({hint})')
            return
        pts = self.get_polygon()
        if not pts:
            self.polygon_label.setText(f'<span style="color:{POLYGON_COLOR}">Polygon: not set</span>')
            return
        preview = ", ".join(f"({x:.0f}, {y:.0f})" for x, y in pts[:4])
        more = " ..." if len(pts) > 4 else ""
        self.polygon_label.setText(
            f'<span style="color:{POLYGON_COLOR}">Polygon: {len(pts)} vertices</span>   {preview}{more}')

    # --- Polygon drawing ---

    def start_drawing(self):
        """Discard the current polygon (if any) and start collecting clicked vertices."""
        self._previous_polygon = self.get_polygon()  # restored by Esc (cancel_drawing)
        if self.polygon_roi is not None:
            self.imv.getView().removeItem(self.polygon_roi)
            self.polygon_roi = None
        self.drawing = True
        self.draw_points = []
        self.draw_preview.setData([], [])
        self.update_polygon_label()

    def on_scene_click(self, ev):
        """Scene click while drawing: add a vertex, or close the polygon if the first vertex is clicked."""
        if not self.drawing or ev.button() != pg.QtCore.Qt.MouseButton.LeftButton or ev.double():
            return
        img = self.imv.getImageItem()
        p = img.mapFromScene(ev.scenePos())  # scene (screen) coordinates -> image pixel coordinates
        rows, cols = self.volume.shape[1:]
        if not (0 <= p.x() <= cols and 0 <= p.y() <= rows):
            return  # click outside the image: ignore
        ev.accept()

        # Close if the click is near the first vertex. Distance measured on screen, so the tolerance is
        # the same at every zoom level (in image pixels it would be tiny when zoomed out, huge when zoomed in).
        if len(self.draw_points) >= 3:
            first = img.mapToScene(pg.QtCore.QPointF(*self.draw_points[0]))
            d = first - ev.scenePos()
            if (d.x() ** 2 + d.y() ** 2) ** 0.5 <= CLOSE_RADIUS_PX:
                self.finish_drawing()
                return

        self.draw_points.append((p.x(), p.y()))
        xs, ys = zip(*self.draw_points)
        self.draw_preview.setData(xs, ys)
        if len(self.draw_points) >= MAX_POLYGON_POINTS:
            self.finish_drawing()
        else:
            self.update_polygon_label()

    def cancel_drawing(self):
        """Esc while drawing: drop the clicked vertices and bring back the previous polygon (if any)."""
        if not self.drawing:
            return
        self.drawing = False
        self.draw_points = []
        self.draw_preview.setData([], [])
        if self._previous_polygon:
            self.set_polygon(self._previous_polygon)
        else:
            self.update_polygon_label()

    def finish_drawing(self):
        """Turn the clicked vertices into an editable closed polygon."""
        self.drawing = False
        self.draw_preview.setData([], [])
        self.set_polygon(self.draw_points)

    def set_polygon(self, points):
        """Replace the current polygon with an editable one through `points` (image pixel coordinates)."""
        if self.polygon_roi is not None:
            self.imv.getView().removeItem(self.polygon_roi)
        self.polygon_roi = LimitedPolyLineROI(points, max_points=MAX_POLYGON_POINTS,
                                              pen=pg.mkPen(POLYGON_COLOR, width=2))
        self.imv.getView().addItem(self.polygon_roi)
        # Emitted when a drag ends (not at every mouse move): cheap place to refresh labels / previews
        self.polygon_roi.sigRegionChangeFinished.connect(self.update_polygon_label)
        self.update_polygon_label()

    # --- Save / load ---

    def build_roi(self):
        """
        Collect the current selection into a validated roi.ROI.
        Raises ValueError with a readable message if something is missing or invalid.
        """
        if self.cranial is None or self.caudal is None:
            raise ValueError("Set both the cranial and the caudal slice first.")
        if self.drawing:
            raise ValueError("Finish the polygon first (click the first vertex to close it).")
        polygon = self.get_polygon()
        if not polygon:
            raise ValueError("Draw the body polygon first.")
        roi = roi_io.ROI(start=min(self.cranial, self.caudal),   # order of the clicks does not matter
                         end=max(self.cranial, self.caudal),     # end is INCLUDED (see fat.py)
                         polygon=polygon,
                         slice_shape=tuple(self.volume.shape[1:]),
                         mask_value=self.config['out_of_mask_value'],
                         offset=self.config['polygon_offset'])
        roi_io.validate_roi(roi, self.volume.shape)  # same checks main.py will do
        return roi

    def save_roi_dialog(self):
        try:
            roi = self.build_roi()
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Cannot save ROI", str(e))
            return
        default = self.roi_path or os.path.join(self.out_dir, "roi.json")
        # Returns (path, selected_filter); path is "" if the user cancels
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save ROI", default, "JSON (*.json)")
        if not path:
            return
        if not path.endswith(".json"):
            path += ".json"
        roi_io.save_roi(path, roi)
        self.roi_path = path
        self.file_label.setText(f"ROI file: {path}  (saved)")

    def load_roi_dialog(self):
        path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load ROI", self.out_dir, "JSON (*.json)")
        if path:
            self.load_roi_file(path)

    def load_roi_file(self, path):
        """Load a ROI JSON (from the viewer, or written by hand from the ImageJ CSVs) and show it."""
        try:
            roi = roi_io.load_roi(path, slice_shape=tuple(self.volume.shape[1:]),
                                  out_mask_value=self.config['out_of_mask_value'],
                                  offset=self.config['polygon_offset'])
            roi_io.validate_roi(roi, self.volume.shape)
        except (OSError, ValueError, KeyError) as e:
            QtWidgets.QMessageBox.warning(self, "Cannot load ROI", f"{path}\n\n{e}")
            return
        # Slices: the JSON only knows start <= end, so start becomes "cranial" and end "caudal"
        self.cranial, self.caudal = roi.start, roi.end
        for line, value in ((self.cranial_line, roi.start), (self.caudal_line, roi.end)):
            line.setValue(value)
            line.show()
        self.drawing = False
        self.draw_preview.setData([], [])
        self.set_polygon(roi.polygon)
        self.imv.setCurrentIndex(roi.start)  # jump to the first slice of the range
        self.update_slice_label()
        self.update_range_label()
        self.roi_path = path
        self.file_label.setText(f"ROI file: {path}  (loaded)")

    # --- Help ---

    def show_help(self):
        QtWidgets.QMessageBox.information(self, "Shortcuts", f"""
<table cellspacing="6">
<tr><td colspan="2"><b>Slices</b></td></tr>
<tr><td>Mouse wheel / two-finger scroll</td><td>previous / next slice</td></tr>
<tr><td>← / →</td><td>previous / next slice (hold to play)</td></tr>
<tr><td>Home / End</td><td>first / last slice</td></tr>
<tr><td>Drag the yellow line (bottom bar)</td><td>jump to a slice</td></tr>
<tr><td colspan="2"><b>View</b></td></tr>
<tr><td>Ctrl + wheel / Ctrl + two-finger scroll</td><td>zoom around the mouse</td></tr>
<tr><td>Left drag on the image</td><td>pan</td></tr>
<tr><td>Right click → View All</td><td>reset zoom</td></tr>
<tr><td>Right bar (histogram)</td><td>drag the handles to change the HU window</td></tr>
<tr><td colspan="2"><b>Selection</b></td></tr>
<tr><td><b style="color:{CRANIAL_COLOR}">C</b></td><td>set current slice as cranial</td></tr>
<tr><td><b style="color:{CAUDAL_COLOR}">V</b></td><td>set current slice as caudal</td></tr>
<tr><td><b style="color:{POLYGON_COLOR}">P</b></td><td>draw a new polygon: click the vertices, click the first one to close
  (closes by itself at {MAX_POLYGON_POINTS})</td></tr>
<tr><td>Esc</td><td>cancel the polygon being drawn</td></tr>
<tr><td>Drag vertex / inside</td><td>move a vertex / the whole polygon</td></tr>
<tr><td>Click on a side</td><td>add a vertex (max {MAX_POLYGON_POINTS})</td></tr>
<tr><td>Right click on a vertex</td><td>Remove handle (min 3)</td></tr>
<tr><td colspan="2"><b>Run</b></td></tr>
<tr><td>R</td><td>run the analysis (when cranial, caudal and polygon are set)</td></tr>
<tr><td>H / F1</td><td>this help</td></tr>
</table>
<p>Settings (HU thresholds): {html.escape(getattr(self, "config_path", None) or "default")}</p>""")

    # --- Analysis ---

    def refresh_run_button(self):
        """Show "Run analysis" only when the current selection would pass validation."""
        try:
            self.build_roi()
            ready = True
        except ValueError:
            ready = False
        self.run_btn.setVisible(ready)

    def run_analysis_dialog(self):
        try:
            roi = self.build_roi()
        except ValueError as e:
            QtWidgets.QMessageBox.warning(self, "Cannot run analysis", str(e))
            return
        # Results are APPENDED (one row per run), so do not ask "replace existing file?"
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Results CSV (rows are appended)", os.path.join(self.out_dir, "results.csv"), "CSV (*.csv)",
            options=QtWidgets.QFileDialog.Option.DontConfirmOverwrite)
        if not path:
            return
        if not path.endswith(".csv"):
            path += ".csv"

        dialog = AnalysisDialog(self)
        dialog.show()
        try:
            # self.volume is not modified: run_analysis masks a copy
            row = run_analysis(self.volume, self.spacing, roi, self.config,
                               patient_id=self.patient_id, progress=dialog.set_step)
            dialog.set_step("Saving results...")
            save_csv(path, row)
        except Exception as e:  # show any failure in the dialog instead of closing the whole program
            dialog.show_result(f"{type(e).__name__}: {e}", ok=False)
        else:
            dialog.show_result(f"{format_result(row)}\n\nData saved in {path}")
        dialog.exec()  # wait here until the user presses Close


APP_NAME = "Rabbit Fat CT"


def app_dir():
    """Folder of the program: next to the executable when packaged (PyInstaller), else the project root."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def find_config(cli_path=None):
    """
    config.yaml to use, first found of:
      1. --config given on the command line;
      2. config.yaml next to the program (a vet / admin can edit thresholds there);
      3. the default copy bundled inside the package (PyInstaller unpacks data files in sys._MEIPASS).
    """
    candidates = [cli_path] if cli_path else []
    candidates.append(os.path.join(app_dir(), "config.yaml"))
    candidates.append(os.path.join(getattr(sys, "_MEIPASS", app_dir()), "config.yaml"))
    for path in candidates:
        if os.path.isfile(path):
            return path
    raise FileNotFoundError("config.yaml not found in: " + ", ".join(candidates))


def install_error_dialog():
    """In a packaged app there is no terminal: show unexpected errors in a dialog instead of vanishing."""
    import traceback
    default_hook = sys.excepthook

    def hook(exc_type, exc, tb):
        default_hook(exc_type, exc, tb)  # still printed when started from a terminal
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        QtWidgets.QMessageBox.critical(None, f"{APP_NAME} - unexpected error", text[-3000:])
    sys.excepthook = hook


def load_with_feedback(path):
    """Load the DICOM folder showing a busy dialog (it can take several seconds). None on error."""
    busy = QtWidgets.QProgressDialog(f"Loading DICOM files from\n{path} ...", None, 0, 0)
    busy.setWindowTitle(APP_NAME)
    busy.setMinimumDuration(0)  # show immediately
    busy.show()
    QtWidgets.QApplication.processEvents()
    try:
        return load_dicom_files(path)
    except (OSError, ValueError) as e:  # no DICOM, several series, unreadable files...
        QtWidgets.QMessageBox.critical(None, APP_NAME, f"Cannot load DICOM folder:\n{path}\n\n{e}")
        return None
    finally:
        busy.close()


def main():
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("-i", "--dicom_dir", type=str, required=False, help="dicom directory path to load")
    parser.add_argument("-c", "--config", type=str, required=False,
                        help="path to config file (default: next to the program, else the bundled one)")
    parser.add_argument("-r", "--roi", type=str, required=False, help="path to ROI JSON file to load")
    parser.add_argument("-o", "--out", type=str, required=False, help="path to output directory")
    args = parser.parse_args()
    if args.roi and not args.dicom_dir:
        parser.error("--roi needs --dicom_dir (a ROI is checked against its CT)")

    app = pg.mkQApp(APP_NAME)
    pg.setConfigOptions(imageAxisOrder='row-major')  # Avoid transposed axis
    # Icon of every window and dialog. Bundled like config.yaml (see packaging/rabbitfat.spec);
    app.setWindowIcon(QtGui.QIcon(os.path.join(getattr(sys, "_MEIPASS", app_dir()), "assets", "icon.png")))
    install_error_dialog()

    config_path = find_config(args.config)
    config = load_config(config_path)

    # The window opens empty: the CT is chosen with File -> Open DICOM folder, or given with --dicom_dir
    # np.clip((vol + 250) / 650 * 255, 0, 255).astype(np.uint8) - use levels=(0, 255) if slow
    win = RoiViewer(config, out_dir=args.out)
    win.config_path = config_path
    win.setWindowTitle(APP_NAME)
    win.resize(1000, 800)
    win.show()
    # If the CT fails to load the error is shown and the window stays empty (the user can open another one)
    if args.dicom_dir and win.load_dicom(args.dicom_dir) and args.roi:
        win.load_roi_file(args.roi)
    return pg.exec()


if __name__ == "__main__":
    sys.exit(main())