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

"""Contents of the extension window: an on/off switch for the info panels and the data file path."""

import omni.ui as ui
from isaacsim.gui.components.element_wrappers import CheckBox, CollapsableFrame, TextBlock
from isaacsim.gui.components.ui_utils import get_style

from . import dt_environment, dt_heatmap, dt_info_panels, dt_people


class UIBuilder:
    def __init__(self, data_file: str):
        self._data_file = data_file
        self.wrapped_ui_elements = []

    def build_ui(self):
        self.cleanup()
        frame = CollapsableFrame("Digital Twin Info Panels", collapsed=False)
        with frame:
            with ui.VStack(style=get_style(), spacing=5, height=0):
                enable_box = CheckBox(
                    "Show Info Panels",
                    default_value=dt_info_panels.is_running(),
                    tooltip="Hover or select shelves, refrigerators, the vending machine and lights to see their data",
                    on_click_fn=self._on_toggle,
                )
                self.wrapped_ui_elements.append(enable_box)

                heat_box = CheckBox(
                    "Show Heatmap",
                    default_value=dt_heatmap.is_running(),
                    tooltip="Placeholder customers, floor heatmap, top aisles (footfall + sales) and the Store Insights window",
                    on_click_fn=self._on_heatmap_toggle,
                )
                self.wrapped_ui_elements.append(heat_box)

                people_box = CheckBox(
                    "People detection (CCTV views)",
                    default_value=dt_people.is_on(),
                    tooltip=("Person boxes (simulated detector) in the views of the 12 CCTV cameras only - never in Cam 1 / 2 / 3. "
                             "The boxes are drawn over the video in the dashboard (Overview > Cameras); same switch as there."),
                    on_click_fn=self._on_people_toggle,
                )
                self.wrapped_ui_elements.append(people_box)

                # Demo: simulated incidents (same as the dashboard's "Incident" menu). Fridge incidents use the
                # selected fridge / door, else a random one.
                ui.Label("Simulate incident (placeholder data)", height=20)
                with ui.HStack(spacing=4, height=24):
                    for label, kind in (("Fridge failure", "fridge_failure"), ("Door open", "door_open")):
                        ui.Button(label, clicked_fn=lambda k=kind: self._incident(k))
                with ui.HStack(spacing=4, height=24):
                    for label, kind in (("Ventilation", "ventilation_failure"), ("AC failure", "ac_failure"),
                                        ("Reset", "reset")):
                        ui.Button(label, clicked_fn=lambda k=kind: self._incident(k))

                TextBlock(
                    "Data File",
                    self._data_file,
                    include_copy_button=True,
                    num_lines=2,
                )

    def _on_toggle(self, enabled: bool):
        if enabled:
            dt_info_panels.start(data_file=self._data_file)
        else:
            dt_info_panels.stop()

    def _on_people_toggle(self, enabled: bool):
        if enabled and dt_people.get() is None:
            dt_people.start(True)
        else:
            dt_people.set_on(enabled)

    def _on_heatmap_toggle(self, enabled: bool):
        if enabled:
            dt_heatmap.start(data_file=self._data_file)
        else:
            dt_heatmap.stop()

    @staticmethod
    def _incident(kind):
        import omni.usd

        target = None
        if kind in ("fridge_failure", "door_open"):
            sel = omni.usd.get_context().get_selection().get_selected_prim_paths()
            target = sel[0] if sel else None
        dt_environment.trigger(kind, target)

    def cleanup(self):
        """Releases the window widgets only; the info panels keep running."""
        for ui_elem in self.wrapped_ui_elements:
            ui_elem.cleanup()
        self.wrapped_ui_elements = []
