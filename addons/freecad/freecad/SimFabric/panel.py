"""The panel. The network waits on another thread (`simfabric.Job`); a timer here copies what it says into the panel."""
import html

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import parts, simfabric

simfabric.CLIENT, simfabric.AGENT = "fabric-addon", "simfabric-freecad"
PROJECT, BRIEF, MOST = "SimFabricProject", "SimFabricBrief", 200


def open_page(where):
    QtGui.QDesktopServices.openUrl(QtCore.QUrl(where))


class Panel(QtWidgets.QDockWidget):
    def __init__(self, parent):
        super().__init__("SimFabric", parent)
        self.setObjectName("SimFabricPanel")
        self.job, self.doc, self.left_out, self.seen = simfabric.Job(), "", [], None
        inside = QtWidgets.QWidget()
        col = QtWidgets.QVBoxLayout(inside)
        self.lead = QtWidgets.QLabel("Have SimFabric test your parts before you build them.")
        self.enter = QtWidgets.QPushButton("Sign in")
        self.brief = QtWidgets.QPlainTextEdit()
        self.brief.setPlaceholderText("What is it, and what must it do?")
        self.brief.setMaximumHeight(90)
        self.test = QtWidgets.QPushButton("Test in SimFabric")
        self.note = QtWidgets.QLabel("Sends each visible solid as one part, in millimetres.")
        self.code, self.said, self.found = QtWidgets.QLabel(), QtWidgets.QLabel(), QtWidgets.QTextBrowser()
        self.code.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        big = self.code.font()
        big.setPointSize(big.pointSize() + 6)
        self.code.setFont(big)
        self.page = QtWidgets.QPushButton("Open on SimFabric")
        for w in (self.lead, self.enter, self.brief, self.test, self.note, self.code, self.said, self.found, self.page):
            if isinstance(w, QtWidgets.QLabel):
                w.setWordWrap(True)
            col.addWidget(w)
        col.addStretch()
        self.setWidget(inside)
        self.enter.clicked.connect(lambda: (self.job.sign_in(open_page), self.draw()))
        self.test.clicked.connect(self.send)
        self.page.clicked.connect(lambda: open_page(f"{simfabric.SITE}/s/{self.kept(PROJECT)}"))
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.draw)
        self.timer.start(500)
        self.draw()

    def kept(self, name):
        """What the open document remembers of SimFabric: saved with it, and gone with it."""
        doc = App.ActiveDocument
        return doc.Meta.get(name, "") if doc else ""

    def keep(self, doc, **what):
        if any(doc.Meta.get(k) != v for k, v in what.items()):
            doc.Meta = {**doc.Meta, **what}

    def send(self):
        doc, brief = App.ActiveDocument, self.brief.toPlainText().strip()
        self.job.trouble = ""
        if not doc:
            self.job.trouble = "Open a document first."
        elif len(brief) < 3:
            self.job.trouble = "Say what it is first."
        else:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            try:
                files, self.left_out = parts.collect(doc)
            except Exception as ex:                                # FreeCAD's own errors come in many kinds, and none may close it
                files, self.left_out = [], []
                self.job.trouble = f"FreeCAD could not export it: {ex}"
            finally:
                QtWidgets.QApplication.restoreOverrideCursor()
            if len(files) > MOST:
                self.job.trouble = f"{len(files)} parts are visible, and {MOST} can be sent: hide what is not part of it."
            elif files:
                self.doc = doc.Name
                self.keep(doc, **{BRIEF: brief})
                self.job.test(brief, "from_freecad", files, known=doc.Meta.get(PROJECT) or None)
            elif not self.job.trouble:
                self.job.trouble = "Nothing visible has a solid body to test."
        self.draw()

    def draw(self):
        job, doc = self.job, App.ActiveDocument
        if job.began:
            began, job.began = job.began, None
            if self.doc in App.listDocuments():
                self.keep(App.getDocument(self.doc), **{PROJECT: began})
        if self.seen != (doc.Name if doc else None):               # another document came to the front: its own words
            self.seen = doc.Name if doc else None
            self.brief.setPlainText(self.kept(BRIEF))
        here = simfabric.signed_in()
        for w, shown in ((self.lead, not here), (self.enter, not here), (self.brief, here), (self.test, here), (self.note, here), (self.code, bool(job.code)),
                         (self.said, bool(job.said or job.trouble)), (self.page, bool(self.kept(PROJECT)))):
            w.setVisible(shown)
        self.enter.setEnabled(not job.busy)
        self.test.setEnabled(not job.busy)
        self.code.setText(job.code)
        self.said.setText(job.trouble or job.said)
        p = job.project if job.project and doc and doc.Name == self.doc else None
        self.found.setVisible(bool(p))
        if p:
            rows = "".join(f"<p><b>{simfabric.mark(c)}</b><br>{html.escape(c['claim'] or c['id'])}</p>" for c in p["checks"])
            out = f"<p>Not sent, because it has no solid body: {html.escape(', '.join(self.left_out))}</p>" if self.left_out else ""
            said = f"<p>{html.escape(simfabric.found(p))}</p>{rows}{out}"
            if said != self.found.property("said"):
                self.found.setProperty("said", said)
                self.found.setHtml(said)

    def closeEvent(self, event):
        self.job.stop = True
        super().closeEvent(event)


def show():
    window = Gui.getMainWindow()
    panel = window.findChild(QtWidgets.QDockWidget, "SimFabricPanel")
    if panel is None:
        panel = Panel(window)
        window.addDockWidget(QtCore.Qt.RightDockWidgetArea, panel)
    panel.show()
    panel.raise_()
    return panel
