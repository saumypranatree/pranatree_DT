# SPDX-FileCopyrightText: Copyright (c) 2022-2025 NVIDIA CORPORATION & AFFILIATES. All rights reserved.
# SPDX-License-Identifier: Apache-2.0
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
# http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
hover.extension.python - Digital Twin Info Panels

The info panels start as soon as the extension is loaded (on_startup), so nothing
has to be opened or run by hand. They keep running across stage open/close
(the panels core handles that itself) and stop only when the extension is
disabled / unloaded, or when switched off in the extension window.

The window (menu: hover.extension.python) only holds an on/off switch and shows
which data file is used.
"""

import asyncio
import gc
import os

import carb
import carb.settings
import omni.ext
import omni.kit.actions.core
import omni.kit.app
import omni.ui as ui
import omni.usd
from isaacsim.gui.components.element_wrappers import ScrollingWindow
from isaacsim.gui.components.menu import MenuItemDescription
from omni.kit.menu.utils import add_menu_items, remove_menu_items

from . import (cctv_scene, dt_cctv, dt_environment, dt_heatmap, dt_info_panels, dt_people, dt_shelf_gaps, dt_store_lights,
               paths, perf_monitor, scene_look, store_lights, store_sim, twin_bridge)
from .global_variables import EXTENSION_DESCRIPTION, EXTENSION_TITLE
from .ui_builder import UIBuilder


SKY_LIGHT_PRIM = "/Root/SkyLight"   # sky dome of the Unreal export (intensity 0 in the file)
# RTX background colour, used when no dome light is seen by the camera (omni.usd.schema.render_settings.rtx:
# omni:rtx:background:source:color, default (0, 0, 0), carb path below)
BACKGROUND_COLOR_SETTING = "/rtx/background/source/color"
SHADOWS_SETTING = "/rtx/shadows/enabled"   # renderer shadow switch (same as twin_bridge.SHADOWS_SETTING)
_SETTINGS_NAMES = ("hover.extension.python",)  # name used in config/extension.toml [settings]


def _setting(ext_id: str, key: str, default=None):
    """Read /exts/<name>/<key>. Checks the real extension name (from its folder, e.g.
    'hover.extensio.python') and the name written in extension.toml, so a folder rename
    does not silently drop the settings."""
    settings = carb.settings.get_settings()
    for name in (_ext_name(ext_id),) + _SETTINGS_NAMES:
        value = settings.get(f"/exts/{name}/{key}")
        if value is not None and value != "":
            return value
    return default


def _flag(value) -> bool:
    """Setting value -> bool (a command line override may arrive as the text "false")."""
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return bool(value)


def _ext_name(ext_id: str) -> str:
    """'hover.extension.python-1.1.0' -> 'hover.extension.python'."""
    name, sep, version = ext_id.rpartition("-")
    return name if sep and version[:1].isdigit() else ext_id


class Extension(omni.ext.IExt):
    def on_startup(self, ext_id: str):
        self.ext_id = ext_id
        self._task = None
        self._stage_task = None

        # Data file: extension setting (config/extension.toml / command line), else <repo>/data/dt_data.json
        data_file = _setting(ext_id, "data_file")
        self._data_file = paths.resolve(data_file) if data_file else paths.default_data_file()

        # Open the store stage, but only while Isaac Sim is starting up: enabling the extension
        # later must never replace a stage the user is working on.
        if _setting(ext_id, "open_stage_on_startup", False) and not omni.kit.app.get_app().is_app_ready():
            stage_path = _setting(ext_id, "stage_path")
            stage_path = paths.resolve(stage_path) if stage_path else paths.default_stage()
            self._stage_task = asyncio.ensure_future(self._open_stage_when_ready(stage_path))

        # Streaming (scripts/run_stream.sh): viewport fills the picture; Store Insights hidden (the web dashboard
        # shows the store data) unless stream_show_insights, then it floats over the viewport
        self._layout_task = None
        self._stream_lighting = str(_setting(ext_id, "stream_lighting", "stage") or "")
        self._stream_insights = _flag(_setting(ext_id, "stream_show_insights", False))
        self._lit_stage = None
        perf_monitor.start()     # "[perf]" FPS / stall log every 5 s + Store Insights line
        profile = str(_setting(ext_id, "stream_render_profile", "default") or "default").strip().lower()
        if _setting(ext_id, "stream_layout", False):
            perf_monitor.apply_profile(profile)
            dt_heatmap.set_stream_layout(True, show_window=self._stream_insights)
            self._layout_task = asyncio.ensure_future(self._apply_stream_layout())
        elif profile == "showcase":
            perf_monitor.apply_profile(profile)     # windowed screenshots: only "showcase" (fast is for the stream)

        # Look of the store (session layer only): hide the skylight glass, optional sky brightness
        self._hide_glass = bool(_setting(ext_id, "hide_ceiling_glass", True))
        self._sky = float(_setting(ext_id, "sky_light_intensity", -1.0))
        self._hide_prims = [x.strip() for x in str(_setting(ext_id, "hide_prims", "") or "").split(",") if x.strip()]
        self._sun = scene_look.sun_settings(lambda key, default: _setting(ext_id, key, default))
        # Look dev 1.17 (docs/LOOK_DEV.md): black background (domes still light), lamp colour temperature, shelf grey
        self._sky_background = scene_look.sky_background(_setting(ext_id, "sky_background", "black"))
        self._lamp_kelvin = scene_look.lamp_temperature(_setting(ext_id, "lamp_color_temperature", 0))
        self._shelf_rgb = scene_look.shelf_color(_setting(ext_id, "shelf_color", ""))
        self._look_touched = []
        self._look_props = []        # [(paths, property names)] removed again on shutdown (scene_look.clear_properties)
        self._saved_bg_color = None  # /rtx/background/source/color before we set it black
        # Renderer shadows at start (setting shadows_enabled; the dashboard can switch them later)
        self._saved_shadows = None
        self._saved_outline = None
        if not _flag(_setting(ext_id, "shadows_enabled", True)):
            settings = carb.settings.get_settings()
            self._saved_shadows = settings.get(SHADOWS_SETTING)
            settings.set(SHADOWS_SETTING, False)
            carb.log_warn(f"[{EXTENSION_TITLE}] renderer shadows off ({SHADOWS_SETTING}, was {self._saved_shadows})")
        self._look_stage = None
        self._stage_sub = omni.usd.get_context().get_stage_event_stream().create_subscription_to_pop(
            self._on_stage_event, name="hover.extension.python.scene_look"
        )
        self._apply_scene_look()

        # Aisle ranking weights (footfall, sales): #1/#2/#3 badges, Store Insights, dashboard Zones page
        store_sim.AISLE_RANK_WEIGHTS = store_sim.parse_rank_weights(_setting(ext_id, "aisle_rank_weights", None))

        # Main functionality starts immediately
        if _setting(ext_id, "panels_autostart", True):
            dt_info_panels.start(data_file=self._data_file)
        dt_heatmap.LIVE_HEAT = _flag(_setting(ext_id, "live_heat", True))
        dt_heatmap.LIVE_NOISE = str(_setting(ext_id, "live_heat_noise", "PERFECT") or "PERFECT").upper()
        if _setting(ext_id, "heatmap_autostart", False):
            dt_heatmap.start(data_file=self._data_file)
        # Simulated store environment (air temperature / humidity / CO2) + fixture temperature incidents
        if _flag(_setting(ext_id, "environment_enabled", True)):
            dt_environment.MARKERS = _flag(_setting(ext_id, "env_markers", True))
            dt_environment.LOW_STOCK_MARKERS = _flag(_setting(ext_id, "low_stock_markers", True))
            dt_environment.SENSOR_POSITION = str(_setting(ext_id, "env_sensor_position", "") or "")
            dt_environment.start(self._data_file)
        # Store lights dimmer (indoor USD lamps + light grid, outdoor on/off, session layer) -> lighting power / lumen + power history
        if _flag(_setting(ext_id, "store_lights_enabled", True)):
            dt_store_lights.start(self._data_file)

        # The 12 virtual CCTV cameras as real USD cameras + visible camera bodies (session layer /DT_Cctv, dt_cctv.py)
        if _flag(_setting(ext_id, "cctv_cameras", True)):
            dt_cctv.BODY_SCALE = float(_setting(ext_id, "cctv_body_scale", cctv_scene.BODY_SCALE))
            dt_cctv.SHOW_BODIES = _flag(_setting(ext_id, "cctv_bodies", True))
            dt_cctv.start()

        # People detection in the CCTV camera views (2D boxes over the video, only through the 12 CCTV cameras; dt_people.py)
        dt_people.start(_flag(_setting(ext_id, "people_detection", True)))

        # Empty-shelf gap detection (switched on by the dashboard button; nothing is scanned or drawn until then)
        dt_shelf_gaps.start(self._data_file)

        # Dashboard bridge (twin_bridge.py): TwinState out / commands in over the stream's custom messages.
        # "auto" = on when streaming (stream_layout).
        bridge = _setting(ext_id, "bridge_enabled", "auto")
        if bridge == "auto":
            bridge = bool(_setting(ext_id, "stream_layout", False))
        else:
            bridge = _flag(bridge)
        if bridge:
            twin_bridge.start(self._data_file)

        # Optional window with the on/off switch
        self.ui_builder = UIBuilder(self._data_file)
        self._window = ScrollingWindow(
            title=EXTENSION_TITLE, width=420, height=300, visible=False, dockPreference=ui.DockPreference.LEFT_BOTTOM
        )
        self._window.set_visibility_changed_fn(self._on_window)

        action_registry = omni.kit.actions.core.get_action_registry()
        action_registry.register_action(
            ext_id,
            f"CreateUIExtension:{EXTENSION_TITLE}",
            self._menu_callback,
            description=f"Show / hide the {EXTENSION_TITLE} window",
        )
        self._menu_items = [
            MenuItemDescription(name=EXTENSION_TITLE, onclick_action=(ext_id, f"CreateUIExtension:{EXTENSION_TITLE}"))
        ]
        add_menu_items(self._menu_items, EXTENSION_TITLE)
        carb.log_warn(f"[{EXTENSION_TITLE}] loaded - {EXTENSION_DESCRIPTION}")

    def on_shutdown(self):
        remove_menu_items(self._menu_items, EXTENSION_TITLE)
        omni.kit.actions.core.get_action_registry().deregister_action(
            self.ext_id, f"CreateUIExtension:{EXTENSION_TITLE}"
        )
        for task in (self._task, self._stage_task, getattr(self, "_layout_task", None)):
            if task is not None:
                task.cancel()
        self._task = self._stage_task = self._layout_task = None
        self.ui_builder.cleanup()
        if self._window:
            self._window.visible = False
            self._window.destroy()
            self._window = None
        self._stage_sub = None
        stage = omni.usd.get_context().get_stage()
        if stage is not None and self._look_touched:
            scene_look.clear(stage, self._look_touched)
        if stage is not None:
            for paths, names in self._look_props:
                scene_look.clear_properties(stage, paths, names)
        self._look_props = []
        if self._saved_bg_color is not None:
            carb.settings.get_settings().set(BACKGROUND_COLOR_SETTING, self._saved_bg_color)
            self._saved_bg_color = None
        twin_bridge.stop()
        if self._saved_outline is not None:
            carb.settings.get_settings().set("/app/viewport/outline/enabled", self._saved_outline)
            self._saved_outline = None
        if self._saved_shadows is not None:     # after the bridge, which restores its own value first
            carb.settings.get_settings().set(SHADOWS_SETTING, self._saved_shadows)
            self._saved_shadows = None
        dt_store_lights.stop()      # removes the dimmer's session-layer overrides
        dt_people.stop()
        dt_shelf_gaps.stop()        # removes /DT_Gaps
        dt_cctv.stop()              # viewport back to its previous camera, removes /DT_Cctv
        dt_environment.stop()
        dt_heatmap.stop()
        dt_info_panels.stop()
        perf_monitor.stop()
        gc.collect()

    # ---------------------------------------------------------------- stage
    async def _open_stage_when_ready(self, stage_path: str):
        app = omni.kit.app.get_app()
        while not app.is_app_ready():
            await app.next_update_async()
        for _ in range(10):  # let Isaac Sim finish creating its own startup stage first
            await app.next_update_async()
        ctx = omni.usd.get_context()
        stage = ctx.get_stage()
        if stage is not None and not stage.GetRootLayer().anonymous:
            return  # a stage was already opened (e.g. from the command line) - leave it alone
        if not os.path.isfile(stage_path):
            carb.log_warn(
                f"[{EXTENSION_TITLE}] stage not found: {stage_path} - download the stage zip from the "
                "GitHub release and unzip it into <repo>/stage/, or set the stage_path setting"
            )
            return
        carb.log_warn(f"[{EXTENSION_TITLE}] opening stage {stage_path}")
        await ctx.open_stage_async(stage_path)

    # ---------------------------------------------------------------- stream layout
    async def _apply_stream_layout(self):
        """Streaming: only the viewport (+ Store Insights if stream_show_insights) is shown. Every other panel is
        hidden, so the docked viewport grows to fill the main window (docked windows always stay behind floating ones, so Store
        Insights stays on top). Main menu bar, status bar, viewport toolbar / tab and the FPS / GPU text are
        hidden too. (Kit's own /app/window/hideUi mode also hides floating windows, so it is not used.)
        Repeated for ~20 s because some panels appear late during startup."""
        app = omni.kit.app.get_app()
        while not app.is_app_ready():
            await app.next_update_async()
        for k in range(10):
            for _ in range(60 if k else 30):
                await app.next_update_async()
            self._stream_layout_pass(log=k in (0, 9))

    def _stream_layout_pass(self, log=False):
        keep = {"Viewport", "DockSpace"} | ({dt_heatmap.WINDOW_TITLE} if self._stream_insights else set())
        hidden = []
        for w in ui.Workspace.get_windows():
            if w.title not in keep and w.visible:
                w.visible = False
                hidden.append(w.title)
        try:
            import omni.kit.mainwindow

            main = omni.kit.mainwindow.get_main_window()
            main.get_main_menu_bar().visible = False
            main.get_status_bar_frame().visible = False
        except Exception as exc:
            carb.log_warn(f"[{EXTENSION_TITLE}] stream layout: menu / status bar: {exc}")
        try:
            from omni.kit.viewport.utility import get_active_viewport_window

            vw = get_active_viewport_window()
            if vw is not None:
                vw.dock_tab_bar_enabled = False
                bar = vw._find_viewport_layer("Menubar", "menubar")   # viewport toolbar (as Kit's hide-UI does)
                if bar is not None:
                    bar.visible = False
                vp_key = f"/persistent/app/viewport/{vw.viewport_api.id}"
                settings = carb.settings.get_settings()
                settings.set(f"{vp_key}/hud/visible", False)
                # The streaming profile shows the viewport grid: drawn on the floor plane around the origin it
                # covered the shelf block with dark grey squares. Also hide the axis gizmo.
                settings.set(f"{vp_key}/guide/grid/visible", False)
                settings.set(f"{vp_key}/guide/axis/visible", False)
                # Kit's orange selection outline (drawn round whatever is selected, e.g. after a dashboard focus / select)
                if self._saved_outline is None:
                    self._saved_outline = settings.get("/app/viewport/outline/enabled")
                settings.set("/app/viewport/outline/enabled", False)
        except Exception as exc:
            carb.log_warn(f"[{EXTENSION_TITLE}] stream layout: viewport toolbar / HUD: {exc}")
        dt_heatmap.set_stream_layout(True, show_window=self._stream_insights)   # floating top-right, or hidden
        self._apply_stream_lighting()
        if log or hidden:
            shown = [w.title for w in ui.Workspace.get_windows() if w.visible]
            carb.log_warn(f"[{EXTENSION_TITLE}] stream layout: hid {hidden} - visible: {shown}")

    def _apply_stream_lighting(self):
        """Set the viewport's lighting mode (as its Lighting menu does) once per opened store stage. Default
        "stage": the store's own lights + /Root/SkyLight (raised by sky_light_intensity - 0 in the file, which
        made "stage" look almost black)."""
        if self._stream_lighting not in ("camera", "stage", "off"):
            return
        stage = omni.usd.get_context().get_stage()
        if stage is None or stage.GetRootLayer().anonymous:
            return
        key = stage.GetRootLayer().identifier
        if key == self._lit_stage:
            return
        action = omni.kit.actions.core.get_action_registry().get_action(
            "omni.kit.viewport.menubar.lighting", f"set_lighting_mode_{self._stream_lighting}")
        if action is None:
            carb.log_warn(f"[{EXTENSION_TITLE}] stream layout: lighting action not found")
            return
        action.execute()
        self._lit_stage = key
        carb.log_warn(f"[{EXTENSION_TITLE}] stream layout: lighting mode '{self._stream_lighting}'")

    # ---------------------------------------------------------------- store look
    def _on_stage_event(self, event):
        if event.type == int(omni.usd.StageEventType.OPENED):
            self._apply_scene_look()

    def _apply_scene_look(self):
        """Once per opened store stage: skylight glass invisible, optional sky intensity, afternoon sun
        (session layer only)."""
        stage = omni.usd.get_context().get_stage()
        if stage is None or stage.GetRootLayer().anonymous:
            return
        key = stage.GetRootLayer().identifier
        if key == self._look_stage:
            return
        self._look_stage = key
        self._look_touched = []
        try:
            if self._hide_glass:
                hidden = scene_look.hide_ceiling_glass(stage, dt_heatmap.BUILDING_PRIM)
                self._look_touched += hidden
                carb.log_warn(f"[{EXTENSION_TITLE}] ceiling glass hidden (session layer): {hidden}")
            for path in self._hide_prims:
                if scene_look.hide(stage, path):
                    self._look_touched.append(path)
                    carb.log_warn(f"[{EXTENSION_TITLE}] hidden (session layer): {path}")
            if self._sky >= 0:
                before = scene_look.set_sky(stage, SKY_LIGHT_PRIM, self._sky)
                if before is not None:
                    self._look_touched.append(SKY_LIGHT_PRIM)
                    carb.log_warn(f"[{EXTENSION_TITLE}] sky light {SKY_LIGHT_PRIM}: {before} -> {self._sky}")
            if self._sun["enabled"]:
                sun = scene_look.add_sun(stage, **{k: v for k, v in self._sun.items() if k != "enabled"})
                shadows = carb.settings.get_settings().get("/rtx/shadows/enabled")
                carb.log_warn(f"[{EXTENSION_TITLE}] sun {sun} (session layer): {self._sun} - "
                              f"/rtx/shadows/enabled = {shadows}")
        except Exception as exc:
            carb.log_error(f"[{EXTENSION_TITLE}] could not apply the store look: {exc}")
        self._look_props = []
        self._apply_look_dev(stage)

    def _apply_look_dev(self, stage):
        """docs/LOOK_DEV.md, session layer only: dome lights hidden from the camera (black background, same lighting),
        colour temperature on the plain-white indoor lamps, constant grey on the shelf bodies."""
        settings = carb.settings.get_settings()
        try:
            if self._sky_background == "black":
                domes = scene_look.set_dome_background(stage, scene_look.dome_lights(stage), False)
                self._look_props.append((domes, [scene_look.PRIMARY_RAY_ATTR]))
                bg = settings.get(BACKGROUND_COLOR_SETTING)
                if bg is not None and any(abs(float(c)) > 1e-6 for c in bg) and self._saved_bg_color is None:
                    self._saved_bg_color = list(bg)
                    settings.set(BACKGROUND_COLOR_SETTING, [0.0, 0.0, 0.0])
                carb.log_warn(f"[{EXTENSION_TITLE}] sky background black: {scene_look.PRIMARY_RAY_ATTR} = false on "
                              f"{domes} (session layer), {BACKGROUND_COLOR_SETTING} was {bg}")
        except Exception as exc:
            carb.log_error(f"[{EXTENSION_TITLE}] sky background: {exc}")
        try:
            if self._lamp_kelvin is not None:
                indoor, _outdoor, _off = store_lights.split_lamps(stage, dt_heatmap.BUILDING_PRIM)
                lamps = scene_look.set_lamp_temperature(stage, scene_look.white_lamps(stage, indoor), self._lamp_kelvin)
                self._look_props.append((lamps, list(scene_look.LAMP_TEMPERATURE_PROPS)))
                carb.log_warn(f"[{EXTENSION_TITLE}] lamp colour temperature {self._lamp_kelvin:.0f} K on {len(lamps)} "
                              f"white indoor lamps (session layer): {lamps}")
        except Exception as exc:
            carb.log_error(f"[{EXTENSION_TITLE}] lamp colour temperature: {exc}")
        try:
            if self._shelf_rgb is not None:
                shaders = scene_look.set_shelf_color(stage, scene_look.shelf_surface_shaders(stage), self._shelf_rgb)
                self._look_props.append((shaders, [scene_look.SHELF_COLOR_PROP]))
                carb.log_warn(f"[{EXTENSION_TITLE}] shelf colour (linear) {tuple(round(c, 3) for c in self._shelf_rgb)} "
                              f"on {len(shaders)} shelf materials (session layer)")
        except Exception as exc:
            carb.log_error(f"[{EXTENSION_TITLE}] shelf colour: {exc}")

    # ---------------------------------------------------------------- window
    def _menu_callback(self):
        self._window.visible = not self._window.visible

    def _on_window(self, visible):
        if self._window and self._window.visible:
            self._build_ui()
        else:
            # Closing the window does NOT stop the panels - only its widgets are released.
            self.ui_builder.cleanup()

    def _build_ui(self):
        with self._window.frame:
            with ui.VStack(spacing=5, height=0):
                self.ui_builder.build_ui()

        async def dock_window():
            await omni.kit.app.get_app().next_update_async()
            viewport = ui.Workspace.get_window("Viewport")
            window = ui.Workspace.get_window(EXTENSION_TITLE)
            if viewport and window:
                window.dock_in(viewport, ui.DockPosition.LEFT, 0.25)
            await omni.kit.app.get_app().next_update_async()

        self._task = asyncio.ensure_future(dock_window())
