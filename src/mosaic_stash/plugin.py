"""The plugin: the Stash panel in a dock (View > Stash, or the S key)."""

from mosaic.plugins import Plugin
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget

from .ui import StashPanel


class StashPlugin(Plugin):
    """Find Stash's scenes by performers, tags and words, and play them in mosaic."""

    name = "Stash"

    def setup(self, context):
        self.context = context
        self.panel = StashPanel(context)
        self.dock = QDockWidget("Stash", context.window)
        self.dock.setObjectName("stash")
        self.dock.setFocusPolicy(Qt.NoFocus)
        self.dock.setWidget(self.panel)
        self.dock.setFeatures(QDockWidget.DockWidgetClosable)
        context.add_dock(self.dock, "S")
        visible = str(context.settings("stash").value("visible", False)).lower() == "true"
        self.dock.setVisible(visible)
        self.dock.visibilityChanged.connect(self.shown)
        context.add_key_handler(self.handle_key)
        if visible:
            self.panel.connect_to_stash()

    def shown(self, visible):
        """The first time the panel shows, it connects."""
        if visible and self.panel.client is None:
            self.panel.connect_to_stash()

    def handle_key(self, key, modifiers):
        if modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False
        if key == Qt.Key_S:
            self.dock.setVisible(not self.dock.isVisible())
            return True
        return False

    def shutdown(self):
        settings = self.context.settings("stash")
        settings.setValue("visible", self.dock.isVisible())
        settings.sync()
        self.panel.close_pool()
