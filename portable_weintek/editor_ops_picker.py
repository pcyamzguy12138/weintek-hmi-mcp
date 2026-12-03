# Source: pcyamzguy12138/weintek-hmi-mcp
"""Read-only picture chooser inspection on the owned disposable project."""
import time
if __package__:from . import editor_ops_native as eb
else:import editor_ops_native as eb


def inspect_picker(pid,parent,out,selector=None):
    if selector is not None:raise ValueError("Public read-only chooser does not infer artwork selection")
    button=eb._child_by_control_id(parent,1207,visible_only=True)
    checkbox=eb._child_by_control_id(parent,1269,visible_only=True)
    if not button["enabled"] or eb._standard_control_values([checkbox])["1269"]["check_state"]!=1:
        raise ValueError("Picture chooser is not enabled on this exact object")
    seen={w["handle"] for w in eb._top_level_window_details(pid)}
    eb._click_native_button(button["handle"])
    until=time.monotonic()+12
    while time.monotonic()<until:
        matches=[w for w in eb._top_level_window_details(pid) if w["handle"] not in seen and w["class_name"]=="#32770"]
        if len(matches)==1:break
        time.sleep(.2)
    else:raise ValueError("Owned picture chooser did not open uniquely")
    dlg=matches[0]
    try:
        controls=eb._child_window_details(dlg["handle"])
        return dict(dialog=dlg,controls=controls,values=eb._standard_control_values(controls),
                    screenshot=eb._capture_window(dlg["handle"],out/"picture-chooser.png"))
    finally:eb._user32().PostMessageW(dlg["handle"],eb.WM_CLOSE,0,0)
