"""The plugin: the Stash panel (View > Stash, or S) to find scenes, and the Stash info
panel (View > Stash info, Shift+S, or the ⓘ button) for the video playing."""

from mosaic.plugins import Plugin
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QStyle

from .info import InfoPanel
from .ui import StashPanel


class StashPlugin(Plugin):
    """Find Stash's scenes by performers, tags and words, play them in mosaic, and see
    what Stash knows of the video playing."""

    name = "Stash"

    def setup(self, context):
        self.context = context
        settings = context.settings("stash")
        self.panel = StashPanel(context)
        self.dock = self.make_dock("Stash", "stash", self.panel)
        context.add_dock(self.dock, "S")
        self.info = InfoPanel(context, self.panel)
        self.info_dock = self.make_dock("Stash info", "stash-info", self.info)
        context.add_dock(self.info_dock, "Shift+S")
        context.add_control_button(
            QStyle.SP_MessageBoxInformation, "Stash info: what Stash knows of this video (Shift+S)",
            lambda: self.info_dock.setVisible(not self.info_dock.isVisible()),
        )
        # Clicking a performer or tag in the info panel searches for it in the Stash panel.
        self.panel.on_filter_added = lambda: self.dock.setVisible(True)

        visible = self.saved(settings, "visible")
        self.dock.setVisible(visible)
        self.dock.visibilityChanged.connect(self.shown)
        if visible:
            self.panel.connect_to_stash()
        self.info_dock.setVisible(self.saved(settings, "info_visible"))
        self.info_dock.visibilityChanged.connect(lambda visible: visible and self.info.refresh())
        context.video_changed.connect(lambda _path: self.info_dock.isVisible() and self.info.refresh())
        context.add_key_handler(self.handle_key)

    @staticmethod
    def saved(settings, key):
        return str(settings.value(key, False)).lower() == "true"

    def make_dock(self, title, name, widget):
        dock = QDockWidget(title, self.context.window)
        dock.setObjectName(name)
        dock.setFocusPolicy(Qt.NoFocus)
        dock.setWidget(widget)
        dock.setFeatures(QDockWidget.DockWidgetClosable)
        return dock

    def shown(self, visible):
        """The first time the panel shows, it connects."""
        if visible and not self.panel.names_loaded:
            self.panel.connect_to_stash()

    def handle_key(self, key, modifiers):
        if modifiers & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False
        if key == Qt.Key_S:
            dock = self.info_dock if modifiers & Qt.ShiftModifier else self.dock
            dock.setVisible(not dock.isVisible())
            return True
        return False

    def shutdown(self):
        settings = self.context.settings("stash")
        settings.setValue("visible", self.dock.isVisible())
        settings.setValue("info_visible", self.info_dock.isVisible())
        settings.sync()
        self.panel.close_pool()
