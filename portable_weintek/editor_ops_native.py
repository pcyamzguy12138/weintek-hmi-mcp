# Source: pcyamzguy12138/weintek-hmi-mcp
"""Reviewed generic editor function closure, with portable discovery and owned-process guards.
Generated mechanically from the pinned source hash below; no private runtime imports.
"""
from __future__ import annotations
import ctypes
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path
from typing import Any
if __package__:
    from . import editor_ops_guard as _guard
    from .interaction_io import read_image_text
else:
    import editor_ops_guard as _guard
    from interaction_io import read_image_text
subprocess = _guard.processes
SOURCE_SHA256 = 'cd1015de95c0f1d0ca8413fc8e32bc5824aab4d2fdaaca0bce6a965e1bb806a9'
EXTRACTED_ROOTS = ['inspect_easybuilder_project_features', 'inspect_easybuilder_history_features', 'inspect_easybuilder_object_properties', 'list_easybuilder_screen_objects', 'audit_easybuilder_windows', 'modify_easybuilder_image_palette', 'modify_easybuilder_object_properties', 'clone_or_delete_easybuilder_text_object']
EXTRACTED_ROOTS += ['export_easybuilder_macros', 'replace_easybuilder_macro_source',
                    'find_easybuilder_address_references', 'replace_easybuilder_address_references',
                    'modify_easybuilder_text_object', 'inventory_easybuilder_windows',
                    'modify_easybuilder_text_object_by_id']
DEFAULT_EBPRO_PATH = None
SELECT_ALL_OBJECTS_COMMAND_ID = 26220
OBJECT_PROPERTIES_COMMAND_ID = 26222
SAVE_PROJECT_COMMAND_ID = 57603
COPY_COMMAND_ID = 57634
PASTE_COMMAND_ID = 57637
NEXT_OBJECT_COMMAND_ID = 26600
MOVE_OBJECT_UP_COMMAND_ID = 26209
MOVE_OBJECT_DOWN_COMMAND_ID = 26210
MOVE_OBJECT_LEFT_COMMAND_ID = 26211
MOVE_OBJECT_RIGHT_COMMAND_ID = 26212
MACRO_EDITOR_COMMAND_ID = 33121
ADDRESS_TAG_LIBRARY_COMMAND_ID = 33450
FIND_REPLACE_ADDRESS_COMMAND_ID = 57636
EASYBUILDER_RIBBON_CONTROL_ID = 59398
HISTORY_FEATURE_LABELS = {'data_sampling': '资料取样', 'event_log': '事件登录', 'recipe_database': '配方数据库'}
HISTORY_FEATURE_DIALOG_TITLES = {'data_sampling': '资料取样', 'event_log': '报警 (事件) 登录', 'recipe_database': '配方数据库'}
WM_CLOSE = 16
WM_SETTEXT = 12
WM_GETTEXT = 13
WM_GETTEXTLENGTH = 14
WM_KEYDOWN = 256
WM_KEYUP = 257
WM_COMMAND = 273
WM_VSCROLL = 277
WM_MOUSEMOVE = 512
WM_LBUTTONDOWN = 513
WM_LBUTTONUP = 514
WM_LBUTTONDBLCLK = 515
BM_CLICK = 245
BM_GETCHECK = 240
CB_GETCOUNT = 326
CB_GETCURSEL = 327
CB_GETLBTEXT = 328
CB_GETLBTEXTLEN = 329
CB_SETCURSEL = 334
CB_SHOWDROPDOWN = 335
CBN_SELCHANGE = 1
LB_SETCURSEL = 390
LB_GETTEXT = 393
LB_GETTEXTLEN = 394
LB_GETCOUNT = 395
LVM_GETITEMCOUNT = 4100
MK_LBUTTON = 1
MOUSEEVENTF_LEFTDOWN = 2
MOUSEEVENTF_LEFTUP = 4
SMTO_ABORTIFHUNG = 2
VK_ESCAPE = 27
VK_RETURN = 13
VK_HOME = 36
VK_DOWN = 40
VK_DELETE = 46
SB_PAGEDOWN = 3
SB_TOP = 6
SW_RESTORE = 9

def _require_windows() -> None:
    if os.name != 'nt' or not hasattr(ctypes, 'WinDLL'):
        raise RuntimeError('EasyBuilder Pro automation is only supported on Windows')

def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest().upper()

def _base_project_stem(path: Path) -> str:
    """Keep chained edit/build artifact names below legacy EasyBuilder path limits."""
    stem = Path(path).stem
    for marker in ('.command_probe_', '.build_'):
        if marker in stem:
            stem = stem.split(marker, 1)[0]
    return stem[:120]

def inspect_easybuilder_project_features(project_path: Path, out_dir: Path, *, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Read project-level macro and address dialogs from a disposable copy."""
    _require_windows()
    import psutil
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    if memory_limit_mb < 512:
        raise ValueError('memory_limit_mb must be at least 512')
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated feature inspection. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{_base_project_stem(project_path)}.feature_inventory_{timestamp}{project_path.suffix.lower()}'
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    manifest_path = out_dir / f'{project_copy.stem}.features.json'
    commands = (('macro_editor', MACRO_EDITOR_COMMAND_ID), ('address_tag_library', ADDRESS_TAG_LIBRARY_COMMAND_ID), ('find_replace_address', FIND_REPLACE_ADDRESS_COMMAND_ID))
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'features': {}, 'interaction': 'read-only allowlisted WM_COMMAND inspection on a disposable copy', 'resource_samples': [], 'notices': []}
    process = None
    main_hwnd: int | None = None
    error: str | None = None
    try:
        popen = subprocess.Popen([str(executable_path), str(project_copy)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(popen.pid)
        result['pid'] = process.pid
        main_hwnd = _wait_for_main_window(process, project_copy.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        time.sleep(1.0)
        for feature_name, command_id in commands:
            feature: dict[str, Any] = {'command_id': command_id, 'opened': False, 'listboxes': [], 'comboboxes': []}
            result['features'][feature_name] = feature
            existing = {item['handle'] for item in _top_level_window_details(process.pid)}
            _post_editor_command(main_hwnd, command_id)
            deadline = time.monotonic() + dialog_timeout
            dialog: dict[str, Any] | None = None
            while time.monotonic() < deadline:
                _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], feature_name)
                candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing]
                if candidates:
                    dialog = candidates[0]
                    break
                time.sleep(0.25)
            if dialog is None:
                feature['error'] = f'No project dialog appeared within {dialog_timeout} seconds'
                continue
            dialog_hwnd = int(dialog['handle'])
            controls = _child_window_details(dialog_hwnd)
            feature['opened'] = True
            feature['dialog'] = dialog
            feature['control_summary'] = _summarize_native_controls(controls)
            feature['controls'] = controls
            for control in controls:
                try:
                    if control['class_name'] == 'ListBox':
                        feature['listboxes'].append({'control_id': control['control_id'], 'items': _listbox_items(control['handle'])})
                    elif control['class_name'] == 'ComboBox':
                        feature['comboboxes'].append({'control_id': control['control_id'], **_combobox_state(control['handle'])})
                except (OSError, RuntimeError, TimeoutError) as exc:
                    feature.setdefault('control_read_errors', []).append({'control_id': control['control_id'], 'error': f'{type(exc).__name__}: {exc}'})
            screenshot = _capture_window(dialog_hwnd, out_dir / f'{project_copy.stem}.{feature_name}.png')
            if screenshot:
                feature['screenshot_path'] = screenshot
            _user32().PostMessageW(dialog_hwnd, WM_CLOSE, 0, 0)
            close_deadline = time.monotonic() + 5.0
            while time.monotonic() < close_deadline:
                if dialog_hwnd not in {item['handle'] for item in _top_level_window_details(process.pid)}:
                    break
                time.sleep(0.2)
            else:
                feature['close_warning'] = 'Dialog remained visible after WM_CLOSE'
        result['ok'] = all((result['features'][name].get('opened', False) for name in ('macro_editor', 'address_tag_library')))
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        result['source_sha256_after'] = _sha256(project_path)
        result['source_unchanged'] = result['source_sha256_before'] == result['source_sha256_after']
        result['copy_sha256_after'] = _sha256(project_copy) if project_copy.exists() else None
        result['copy_unchanged'] = result['copy_sha256_before'] == result['copy_sha256_after']
        if error:
            result['error'] = error
        if process is not None:
            result['forced_cleanup'] = _close_owned_process(process, main_hwnd)
        result['finished_at'] = datetime.now().isoformat(timespec='seconds')
        result['manifest_path'] = str(manifest_path)
        manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result

def _normalize_history_feature_names(features: list[str] | tuple[str, ...] | None) -> tuple[str, ...]:
    if features is None:
        return tuple(HISTORY_FEATURE_LABELS)
    normalized = tuple((str(item).strip() for item in features))
    if not normalized:
        raise ValueError('features must contain at least one history feature')
    if len(normalized) != len(set(normalized)):
        raise ValueError('features must not contain duplicates')
    unsupported = [item for item in normalized if item not in HISTORY_FEATURE_LABELS]
    if unsupported:
        raise ValueError(f'Unsupported history features: {unsupported}; allowed: {list(HISTORY_FEATURE_LABELS)}')
    return normalized

def _history_feature_count(feature_name: str, controls: list[dict[str, Any]]) -> dict[str, Any]:
    visible = [item for item in controls if item.get('visible')]
    if feature_name == 'recipe_database':
        listviews = [item for item in visible if item.get('class_name') == 'SysListView32']
        if len(listviews) != 1:
            raise LookupError(f'Expected one visible recipe SysListView32, found {len(listviews)}')
        count = _send_message_timeout(listviews[0]['handle'], LVM_GETITEMCOUNT)
        if count < 0 or count > 10000:
            raise RuntimeError(f'Invalid recipe list item count: {count}')
        return {'configured_count': count, 'capacity': None, 'source': 'SysListView32'}
    count_control_id = 1289 if feature_name == 'data_sampling' else 1290
    matches = [item for item in visible if item.get('class_name') == 'Static' and item.get('control_id') == count_control_id]
    if len(matches) != 1:
        raise LookupError(f'Expected one visible {feature_name} count control {count_control_id}, found {len(matches)}')
    match = re.fullmatch('\\s*(\\d+)\\s*/\\s*(\\d+)\\s*', matches[0].get('title', ''))
    if not match:
        raise RuntimeError(f"Could not parse {feature_name} count from {matches[0].get('title')!r}")
    return {'configured_count': int(match.group(1)), 'capacity': int(match.group(2)), 'source': f'Static:{count_control_id}'}

def _visible_history_status(controls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{'control_id': item.get('control_id'), 'class_name': item.get('class_name'), 'text': item.get('title', ''), 'enabled': bool(item.get('enabled'))} for item in controls if item.get('visible') and item.get('title') and (item.get('class_name') in {'Static', 'Button'})]

def _easybuilder_ribbon(main_hwnd: int) -> dict[str, Any]:
    matches = [control for control in _child_window_details(main_hwnd) if control['control_id'] == EASYBUILDER_RIBBON_CONTROL_ID and control['class_name'].startswith('EBRibbonBar') and control['visible']]
    if len(matches) != 1:
        raise LookupError(f'Expected one visible EasyBuilder ribbon, found {len(matches)}')
    return matches[0]

def _click_easybuilder_ribbon_text(main_hwnd: int, label: str, screenshot_path: Path) -> dict[str, Any]:
    from PIL import Image
    captured = _capture_window(main_hwnd, screenshot_path)
    if not captured:
        raise RuntimeError(f'Could not capture EasyBuilder main window: {screenshot_path}')
    ocr = read_image_text(screenshot_path)
    if ocr.get('error'):
        raise RuntimeError(f"Ribbon OCR failed: {ocr['error']}")
    match = _find_ocr_match(ocr, label)
    ribbon = _easybuilder_ribbon(main_hwnd)
    ribbon_rect = _window_rect(ribbon['handle'])
    with Image.open(screenshot_path) as image:
        capture_size = [image.width, image.height]
    scale = (ribbon_rect[2] - ribbon_rect[0]) / capture_size[0]
    ribbon_capture_height = (ribbon_rect[3] - ribbon_rect[1]) / scale
    ribbon_matches = [item for item in match['matches'] if 0 <= item['center'][1] < ribbon_capture_height]
    if not ribbon_matches:
        raise LookupError(f'No OCR match for {label!r} fell inside the EasyBuilder ribbon')
    selected = min(ribbon_matches, key=lambda item: (item['center'][1], item['center'][0]))
    screen_point = [round(ribbon_rect[0] + selected['center'][0] * scale), round(ribbon_rect[1] + selected['center'][1] * scale)]
    if not (ribbon_rect[0] <= screen_point[0] < ribbon_rect[2] and ribbon_rect[1] <= screen_point[1] < ribbon_rect[3]):
        raise RuntimeError(f'OCR point {screen_point} is outside EasyBuilder ribbon {ribbon_rect}')
    click = _foreground_click_restore_cursor(main_hwnd, ribbon['handle'], screen_point[0], screen_point[1])
    if not click['focus_succeeded']:
        raise RuntimeError('Could not focus the isolated EasyBuilder ribbon')
    return {'label': label, 'ocr': {'text': selected['text'], 'score': selected['score'], 'center': selected['center'], 'all_match_count': match['match_count'], 'ribbon_match_count': len(ribbon_matches), 'selection_rule': 'topmost match inside the ribbon'}, 'capture_size': capture_size, 'ribbon_rect': ribbon_rect, 'scale': scale, 'click': click}

def _activate_easybuilder_ribbon_tab(main_hwnd: int, tab_label: str, expected_label: str, out_dir: Path, artifact_stem: str, max_attempts: int=3) -> dict[str, Any]:
    attempts = []
    for attempt in range(1, max_attempts + 1):
        click = _click_easybuilder_ribbon_text(main_hwnd, tab_label, out_dir / f'{artifact_stem}.tab_attempt_{attempt}.png')
        time.sleep(1.5)
        verification_path = out_dir / f'{artifact_stem}.tab_verify_{attempt}.png'
        if not _capture_window(main_hwnd, verification_path):
            raise RuntimeError('Could not capture EasyBuilder ribbon-tab verification')
        verification_ocr = read_image_text(verification_path)
        if verification_ocr.get('error'):
            raise RuntimeError(f"Ribbon-tab verification OCR failed: {verification_ocr['error']}")
        try:
            match = _find_ocr_match(verification_ocr, expected_label)
        except LookupError:
            match = None
        attempts.append({'attempt': attempt, 'click': click, 'verification_screenshot_path': str(verification_path), 'expected_label_found': match is not None})
        if match is not None:
            return {'tab_label': tab_label, 'expected_label': expected_label, 'attempt_count': attempt, 'attempts': attempts, 'verification': {'text': match['selected']['text'], 'score': match['selected']['score']}}
    raise RuntimeError(f'EasyBuilder ribbon tab {tab_label!r} did not expose {expected_label!r} after {max_attempts} verified clicks')

def _export_event_sheet(pid, dialog, out_dir, timeout, *, sampling=False):
    import re

    def one(cs, cls, **kw):
        hits = [c for c in cs if c['class_name'] == cls and c['visible'] and c['enabled'] and all((c[k] == v for k, v in kw.items()))]
        if len(hits) != 1:
            raise ValueError('原生导出控件不唯一：' + str((cls, kw, len(hits))))
        return hits[0]
    existing = {w['handle'] for w in _top_level_window_details(pid)}
    export = one(_child_window_details(dialog), 'Button', control_id=1146 if sampling else 2278, title='导出...')
    _click_native_button(export['handle'])
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        wins = [w for w in _top_level_window_details(pid) if w['handle'] not in existing and w['class_name'] == '#32770']
        if len(wins) == 1:
            break
        time.sleep(0.15)
    else:
        raise ValueError('未出现唯一的事件导出文件窗口')
    w = wins[0]
    if w['title'] not in ('另存为', '另存為', '保存', '导出', 'Save As'):
        raise ValueError('未识别的导出窗口：' + w['title'])
    time.sleep(0.4)
    cs = _child_window_details(w['handle'])
    ok = one(cs, 'Button', control_id=1)
    if not any((key in ok['title'] for key in ('保存', '儲存', 'Save'))):
        raise ValueError('不是保存按钮：' + ok['title'])
    options = [_combobox_state(c['handle'])['selected_text'] for c in cs if c['class_name'] == 'ComboBox' and c['visible']]
    exts = set(re.findall('\\*\\.(xlsx|xls|csv)\\b', ' '.join(options), re.I))
    if sampling and exts == {'xlsx', 'xls'}:
        exts = {'xlsx'}
    if len(exts) != 1:
        raise ValueError('不能唯一确定导出的表格格式：' + str(options))
    ext = next(iter(exts)).lower()
    target = out_dir / (('official-sampling.' if sampling else 'official-events.') + ext)
    if target.exists():
        raise FileExistsError(target)
    edits = [c for c in cs if c['class_name'] == 'Edit' and c['visible'] and c['enabled']]
    if len(edits) > 1:
        edits = [c for c in edits if c['control_id'] in (1001, 1152)]
    if len(edits) != 1:
        raise ValueError('不能唯一确定文件名输入框')
    _set_native_text(edits[0]['handle'], str(target))
    _click_native_button(ok['handle'])
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if not any((x['handle'] == w['handle'] for x in _top_level_window_details(pid))) and target.is_file() and (target.stat().st_size > 0):
            time.sleep(0.6)
            more = [m for m in _top_level_window_details(pid) if m['handle'] not in existing and m['class_name'] == '#32770']
            message = None
            if more:
                if len(more) != 1:
                    raise ValueError('事件导出后有多个未识别的提示')
                controls = _child_window_details(more[0]['handle'])
                labels = [c['title'] for c in controls if c['visible'] and c['class_name'] == 'Static' and c['title']]
                buttons = [c for c in controls if c['visible'] and c['enabled'] and (c['class_name'] == 'Button')]
                success = {'成功', '导出成功。', '导出成功!', '导出完成。', '导出完成!', '导出成功', '导出完成', '导出成功！', '导出完成！'}
                if more[0]['title'] != 'EasyBuilder Pro' or len(labels) != 1 or labels[0].strip() not in success or (len(buttons) != 1) or (buttons[0]['title'] not in ('确定', 'OK')):
                    raise ValueError('未识别的原生导出结果：' + str((more[0]['title'], labels, [c['title'] for c in buttons])))
                message = dict(text=labels[0], button=buttons[0]['title'], controlId=buttons[0]['control_id'])
                _click_native_button(buttons[0]['handle'])
                time.sleep(0.3)
            return dict(path=str(target), sha256=_sha256(target).lower(), bytes=target.stat().st_size, selectedFileType=options, saveDialogTitle=w['title'], completionMessage=message)
        time.sleep(0.2)
    raise TimeoutError('原生导出未产生所选文件；不处理覆盖或其他未知提示')

def inspect_easybuilder_history_features(project_path: Path, out_dir: Path, *, features: list[str] | tuple[str, ...] | None=None, export_event_sheet: bool=False, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024, use_foreground_input: bool=False) -> dict[str, Any]:
    """Inspect history feature definitions through bounded ribbon input on a copy."""
    _require_windows()
    import psutil
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    selected_features = _normalize_history_feature_names(features)
    if export_event_sheet and ('event_log' not in selected_features or out_dir.exists() or out_dir.is_relative_to(project_path.parent) or out_dir.is_relative_to(executable_path.parent)):
        raise ValueError('原生事件导出需要勾选 event_log，并使用原件和安装目录以外的新目录')
    if not use_foreground_input:
        raise ValueError("History feature inspection requires use_foreground_input=True so EasyBuilder's self-drawn ribbon can receive three bounded clicks with cursor restoration")
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    if memory_limit_mb < 512:
        raise ValueError('memory_limit_mb must be at least 512')
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated history inspection. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=not export_event_sheet)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{_base_project_stem(project_path)}.history_inventory_{timestamp}{project_path.suffix.lower()}'
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    manifest_path = out_dir / f'{project_copy.stem}.history.json'
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'requested_features': list(selected_features), 'features': {}, 'interaction': 'allowlisted OCR-targeted EasyBuilder ribbon clicks with foreground opt-in and cursor restoration; read-only dialogs on a disposable copy', 'resource_samples': [], 'notices': []}
    process = None
    main_hwnd: int | None = None
    error: str | None = None
    try:
        popen = subprocess.Popen([str(executable_path), str(project_copy)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(popen.pid)
        result['pid'] = process.pid
        main_hwnd = _wait_for_main_window(process, project_copy.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        time.sleep(2.0)
        result['notices'].extend(_close_known_startup_dialogs(process.pid))
        result['history_tab'] = _activate_easybuilder_ribbon_tab(main_hwnd, '资料/历史', HISTORY_FEATURE_LABELS[selected_features[0]], out_dir, project_copy.stem)
        for feature_name in selected_features:
            _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], feature_name)
            existing = {item['handle'] for item in _top_level_window_details(process.pid)}
            ribbon_click = _click_easybuilder_ribbon_text(main_hwnd, HISTORY_FEATURE_LABELS[feature_name], out_dir / f'{project_copy.stem}.{feature_name}.before_click.png')
            deadline = time.monotonic() + dialog_timeout
            dialog: dict[str, Any] | None = None
            while time.monotonic() < deadline:
                candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing and item['class_name'] == '#32770']
                if candidates:
                    dialog = candidates[-1]
                    break
                time.sleep(0.25)
            if dialog is None:
                raise TimeoutError(f'No {feature_name} dialog appeared within {dialog_timeout} seconds')
            expected_title = HISTORY_FEATURE_DIALOG_TITLES[feature_name]
            if dialog['title'] != expected_title:
                raise RuntimeError(f"Unexpected {feature_name} dialog title: {dialog['title']!r}; expected {expected_title!r}")
            dialog_hwnd = int(dialog['handle'])
            time.sleep(0.5)
            controls = _child_window_details(dialog_hwnd)
            screenshot_path = out_dir / f'{project_copy.stem}.{feature_name}.png'
            if not _capture_window(dialog_hwnd, screenshot_path):
                raise RuntimeError(f'Could not capture {feature_name} dialog')
            dialog_ocr = read_image_text(screenshot_path)
            if dialog_ocr.get('error'):
                raise RuntimeError(f"{feature_name} dialog OCR failed: {dialog_ocr['error']}")
            count = _history_feature_count(feature_name, controls)
            control_summary = _summarize_native_controls(controls)
            result['features'][feature_name] = {'label': HISTORY_FEATURE_LABELS[feature_name], 'opened': True, 'dialog': {**dialog, 'rect': _window_rect(dialog_hwnd)}, 'count': count, 'has_configuration': count['configured_count'] > 0, 'control_summary': {key: control_summary[key] for key in ('count', 'visible_count', 'enabled_count', 'class_counts')}, 'control_values': _compact_control_values(controls), 'visible_status': _visible_history_status(controls), 'ocr_texts': [str(item) for item in dialog_ocr.get('texts', [])], 'screenshot_path': str(screenshot_path), 'ribbon_click': ribbon_click}
            if feature_name == 'event_log' and export_event_sheet:
                result['features'][feature_name]['nativeExport'] = _export_event_sheet(process.pid, dialog_hwnd, out_dir, dialog_timeout)
                leave = [c for c in _child_window_details(dialog_hwnd) if c['class_name'] == 'Button' and c['visible'] and c['enabled'] and (c['control_id'] == 1) and (c['title'] == '离开')]
                if len(leave) != 1:
                    raise ValueError('原生事件窗口没有可用的离开按钮')
                _click_native_button(leave[0]['handle'])
            elif not _user32().PostMessageW(dialog_hwnd, WM_CLOSE, 0, 0):
                raise ctypes.WinError(ctypes.get_last_error())
            close_deadline = time.monotonic() + 5.0
            while time.monotonic() < close_deadline:
                if dialog_hwnd not in {item['handle'] for item in _top_level_window_details(process.pid)}:
                    break
                time.sleep(0.2)
            else:
                raise TimeoutError(f'{feature_name} dialog remained visible after WM_CLOSE')
            time.sleep(0.5)
        result['ok'] = len(result['features']) == len(selected_features)
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        result['source_sha256_after'] = _sha256(project_path)
        result['source_unchanged'] = result['source_sha256_after'] == source_hash_before
        result['copy_sha256_after'] = _sha256(project_copy) if project_copy.exists() else None
        result['copy_unchanged'] = result['copy_sha256_after'] == copy_hash_before
        result['ok'] = bool(result['ok'] and result['source_unchanged'] and result['copy_unchanged'])
        if error:
            result['error'] = error
        if process is not None:
            result['forced_cleanup'] = _close_owned_process(process, main_hwnd)
        samples = result.pop('resource_samples', [])
        if samples:
            result['resource_summary'] = {'sample_count': len(samples), 'peak_working_set_mb': max((item['working_set_mb'] for item in samples)), 'peak_private_mb': max((item['private_mb'] for item in samples)), 'minimum_available_system_mb': min((item['available_system_mb'] for item in samples))}
        result['finished_at'] = datetime.now().isoformat(timespec='seconds')
        result['manifest_path'] = str(manifest_path)
        manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result

def _user32():
    return _guard.user32()

def _window_title(user32, hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(max(1, length + 1))
    user32.GetWindowTextW(hwnd, buffer, len(buffer))
    title = buffer.value
    if '�' in title:
        ansi_title = _window_title_ansi(user32, hwnd)
        if ansi_title and ansi_title.count('�') < title.count('�'):
            return ansi_title
    return title

def _window_title_ansi(user32, hwnd: int) -> str:
    length = user32.GetWindowTextLengthA(hwnd)
    buffer = ctypes.create_string_buffer(max(1, length + 1))
    user32.GetWindowTextA(hwnd, buffer, len(buffer))
    candidates = [buffer.value.decode(encoding, errors='replace') for encoding in ('mbcs', 'gb18030', 'utf-8')]
    return min(candidates, key=lambda item: item.count('�'))

def _window_class(user32, hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buffer, len(buffer))
    return buffer.value

def _top_level_windows_for_pid(pid: int) -> list[tuple[int, str]]:
    user32 = _user32()
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    windows: list[tuple[int, str]] = []

    @callback_type
    def callback(hwnd, _lparam):
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        if process_id.value == pid and user32.IsWindowVisible(hwnd):
            title = _window_title(user32, hwnd)
            if title:
                windows.append((int(hwnd), title))
        return True
    if not user32.EnumWindows(callback, 0):
        error = ctypes.get_last_error()
        if error:
            raise ctypes.WinError(error)
    return windows

def _top_level_window_details(pid: int) -> list[dict[str, Any]]:
    user32 = _user32()
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    windows: list[dict[str, Any]] = []

    @callback_type
    def callback(hwnd, _lparam):
        process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(process_id))
        if process_id.value == pid and user32.IsWindowVisible(hwnd):
            windows.append({'handle': int(hwnd), 'title': _window_title(user32, hwnd), 'class_name': _window_class(user32, hwnd)})
        return True
    if not user32.EnumWindows(callback, 0):
        error = ctypes.get_last_error()
        if error:
            raise ctypes.WinError(error)
    return windows

def _child_window_details(root_hwnd: int) -> list[dict[str, Any]]:
    user32 = _user32()
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    windows: list[dict[str, Any]] = []

    @callback_type
    def callback(hwnd, _lparam):
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        windows.append({'handle': int(hwnd), 'parent': int(user32.GetParent(hwnd) or 0), 'control_id': int(user32.GetDlgCtrlID(hwnd)), 'title': _window_title(user32, hwnd), 'class_name': _window_class(user32, hwnd), 'enabled': bool(user32.IsWindowEnabled(hwnd)), 'visible': bool(user32.IsWindowVisible(hwnd)), 'rect': [rect.left, rect.top, rect.right, rect.bottom]})
        return True
    if not user32.EnumChildWindows(root_hwnd, callback, 0):
        error = ctypes.get_last_error()
        if error:
            raise ctypes.WinError(error)
    return windows

def _window_rect(hwnd: int) -> list[int]:
    rect = wintypes.RECT()
    if not _user32().GetWindowRect(hwnd, ctypes.byref(rect)):
        raise ctypes.WinError(ctypes.get_last_error())
    return [rect.left, rect.top, rect.right, rect.bottom]

def _palette_swatch_image_point(popup_image_width: int, popup_image_height: int, palette_index: int) -> tuple[int, int]:
    """Return the center of one swatch in EasyBuilder's 6-by-2 palette grid."""
    if popup_image_width <= 0 or popup_image_height <= 0:
        raise ValueError('popup image dimensions must be positive')
    if not 0 <= palette_index <= 11:
        raise ValueError('palette_index must be between 0 and 11')
    row, column = divmod(palette_index, 6)
    grid_left = popup_image_width * 4 / 223
    grid_top = popup_image_height * 4 / 122
    grid_width = popup_image_width * 216 / 223
    grid_height = popup_image_height * 72 / 122
    return (round(grid_left + (column + 0.5) * grid_width / 6), round(grid_top + (row + 0.5) * grid_height / 2))

def _send_message_timeout(hwnd: int, message: int, wparam: int=0, lparam: int=0, timeout_ms: int=3000, ansi: bool=False) -> int:
    user32 = _user32()
    send = user32.SendMessageTimeoutA if ansi else user32.SendMessageTimeoutW
    send.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    send.restype = wintypes.LPARAM
    result = ctypes.c_size_t()
    if not send(hwnd, message, wparam, lparam, SMTO_ABORTIFHUNG, timeout_ms, ctypes.byref(result)):
        raise TimeoutError(f'Window message 0x{message:04X} timed out for HWND {hwnd}')
    return int(result.value)

def _child_by_control_id(root_hwnd: int, control_id: int, *, visible_only: bool=False) -> dict[str, Any]:
    matches = [item for item in _child_window_details(root_hwnd) if item['control_id'] == control_id]
    if visible_only:
        matches = [item for item in matches if item['visible']]
    if len(matches) != 1:
        raise LookupError(f'Expected one child control ID {control_id} under HWND {root_hwnd}, found {len(matches)}')
    return matches[0]

def _listbox_items(hwnd: int, max_items: int=10000) -> list[str]:
    count = _send_message_timeout(hwnd, LB_GETCOUNT)
    if count < 0 or count > max_items:
        raise RuntimeError(f'Invalid ListBox item count: {count}')
    items = []
    for index in range(count):
        length = _send_message_timeout(hwnd, LB_GETTEXTLEN, index)
        if length > 32768:
            raise RuntimeError(f'ListBox item {index} is unexpectedly long: {length}')
        buffer = ctypes.create_unicode_buffer(max(1, length + 1))
        copied = _send_message_timeout(hwnd, LB_GETTEXT, index, ctypes.addressof(buffer))
        if copied < 0:
            raise RuntimeError(f'Could not read ListBox item {index}')
        items.append(buffer.value)
    return items

def _object_list_item_id(item: str) -> str:
    return item.split('\t', 1)[0].strip()

def _select_listbox_item(hwnd: int, items: list[str], text: str) -> int:
    normalized = text.strip().casefold()
    matches = [index for index, item in enumerate(items) if _object_list_item_id(item).casefold() == normalized]
    if len(matches) != 1:
        raise LookupError(f'Expected one ListBox item {text!r}, found {len(matches)} in {items}')
    index = matches[0]
    selected = _send_message_timeout(hwnd, LB_SETCURSEL, index)
    if selected != index:
        raise RuntimeError(f'ListBox selection failed: requested {index}, returned {selected}')
    return index

def _control_text(hwnd: int, max_chars: int=65536) -> str:
    length = _send_message_timeout(hwnd, WM_GETTEXTLENGTH)
    if length > max_chars:
        raise RuntimeError(f'Control text is unexpectedly long: {length}')
    buffer = ctypes.create_unicode_buffer(max(1, length + 1))
    _send_message_timeout(hwnd, WM_GETTEXT, len(buffer), ctypes.addressof(buffer))
    text = buffer.value
    if '�' in text:
        direct_ansi_text = _window_title_ansi(_user32(), hwnd)
        if direct_ansi_text and direct_ansi_text.count('�') < text.count('�'):
            return direct_ansi_text
        ansi_length = _send_message_timeout(hwnd, WM_GETTEXTLENGTH, ansi=True)
        ansi_buffer = ctypes.create_string_buffer(max(1, ansi_length + 1))
        _send_message_timeout(hwnd, WM_GETTEXT, len(ansi_buffer), ctypes.addressof(ansi_buffer), ansi=True)
        ansi_text = ansi_buffer.value.decode('mbcs', errors='replace')
        if ansi_text.count('�') < text.count('�'):
            return ansi_text
    return text

def _combobox_state(hwnd: int, max_items: int=1000) -> dict[str, Any]:
    count = _send_message_timeout(hwnd, CB_GETCOUNT)
    if count > max_items:
        raise RuntimeError(f'ComboBox item count is unexpectedly large: {count}')
    selected_index = _send_message_timeout(hwnd, CB_GETCURSEL)
    items = []
    for index in range(count):
        length = _send_message_timeout(hwnd, CB_GETLBTEXTLEN, index)
        if length > 32768:
            raise RuntimeError(f'ComboBox item {index} is unexpectedly long: {length}')
        buffer = ctypes.create_unicode_buffer(max(1, length + 1))
        _send_message_timeout(hwnd, CB_GETLBTEXT, index, ctypes.addressof(buffer))
        text = buffer.value
        if '�' in text:
            ansi_length = _send_message_timeout(hwnd, CB_GETLBTEXTLEN, index, ansi=True)
            ansi_buffer = ctypes.create_string_buffer(max(1, ansi_length + 1))
            _send_message_timeout(hwnd, CB_GETLBTEXT, index, ctypes.addressof(ansi_buffer), ansi=True)
            ansi_text = ansi_buffer.value.decode('mbcs', errors='replace')
            if ansi_text.count('�') < text.count('�'):
                text = ansi_text
        items.append(text)
    current_text = _control_text(hwnd)
    return {'selected_index': selected_index if 0 <= selected_index < count else None, 'selected_text': current_text or (items[selected_index] if 0 <= selected_index < count else ''), 'items': items}

def _set_combobox_index(control: dict[str, Any], index: int) -> None:
    state = _combobox_state(control['handle'])
    if index < 0 or index >= len(state['items']):
        raise ValueError(f'ComboBox index out of range: {index}')
    selected = _send_message_timeout(control['handle'], CB_SETCURSEL, index)
    if selected != index:
        raise RuntimeError(f'ComboBox selection failed: requested {index}, returned {selected}')
    parent = control['parent']
    wparam = CBN_SELCHANGE << 16 | int(control['control_id']) & 65535
    if not _user32().PostMessageW(parent, WM_COMMAND, wparam, control['handle']):
        raise ctypes.WinError(ctypes.get_last_error())

def _select_combobox_index_with_keys(control: dict[str, Any], index: int) -> None:
    state = _combobox_state(control['handle'])
    if index < 0 or index >= len(state['items']):
        raise ValueError(f'ComboBox index out of range: {index}')
    _send_message_timeout(control['handle'], CB_SHOWDROPDOWN, 1)
    _post_key(control['handle'], VK_HOME)
    for _ in range(index):
        _post_key(control['handle'], VK_DOWN)
    _post_key(control['handle'], VK_RETURN)

def _standard_control_values(controls: list[dict[str, Any]]) -> dict[str, Any]:
    values: dict[str, Any] = {}
    for control in controls:
        if not control.get('visible'):
            continue
        control_id = str(control.get('control_id', 0))
        class_name = control.get('class_name', '')
        try:
            if class_name == 'ComboBox':
                values[control_id] = {'kind': 'combobox', **_combobox_state(control['handle'])}
            elif class_name in {'Edit', 'RichEdit20W', 'RichEdit20A'}:
                values[control_id] = {'kind': 'text', 'text': _control_text(control['handle'])}
            elif class_name == 'Button':
                values[control_id] = {'kind': 'button', 'text': control.get('title', ''), 'check_state': _send_message_timeout(control['handle'], BM_GETCHECK)}
        except (OSError, RuntimeError, TimeoutError) as exc:
            values[control_id] = {'kind': class_name, 'error': f'{type(exc).__name__}: {exc}'}
    return values

def _compact_control_values(controls: list[dict[str, Any]]) -> dict[str, Any]:
    values = _standard_control_values(controls)
    for value in values.values():
        items = value.pop('items', None)
        if items is not None:
            value['item_count'] = len(items)
    return values

def _click_native_button(hwnd: int) -> None:
    if not _user32().PostMessageW(hwnd, BM_CLICK, 0, 0):
        raise ctypes.WinError(ctypes.get_last_error())

def _set_native_text(hwnd: int, value: str) -> None:
    buffer = ctypes.create_unicode_buffer(str(value))
    _send_message_timeout(hwnd, WM_SETTEXT, 0, ctypes.addressof(buffer))
    if _control_text(hwnd) != str(value):
        raise RuntimeError(f'Native text verification failed for HWND {hwnd}')

def _post_client_double_click(hwnd: int, x: int, y: int) -> None:
    if x < 0 or y < 0 or x > 65535 or (y > 65535):
        raise ValueError(f'Client coordinates out of range: ({x}, {y})')
    user32 = _user32()
    lparam = int(y) << 16 | int(x)
    messages = ((WM_MOUSEMOVE, 0), (WM_LBUTTONDOWN, MK_LBUTTON), (WM_LBUTTONUP, 0), (WM_LBUTTONDBLCLK, MK_LBUTTON), (WM_LBUTTONUP, 0))
    for message, wparam in messages:
        if not user32.PostMessageW(hwnd, message, wparam, lparam):
            raise ctypes.WinError(ctypes.get_last_error())
        time.sleep(0.04)

def _post_client_click(hwnd: int, x: int, y: int) -> None:
    if x < 0 or y < 0 or x > 65535 or (y > 65535):
        raise ValueError(f'Client coordinates out of range: ({x}, {y})')
    user32 = _user32()
    lparam = int(y) << 16 | int(x)
    for message, wparam in ((WM_MOUSEMOVE, 0), (WM_LBUTTONDOWN, MK_LBUTTON), (WM_LBUTTONUP, 0)):
        if not user32.PostMessageW(hwnd, message, wparam, lparam):
            raise ctypes.WinError(ctypes.get_last_error())
        time.sleep(0.04)

def _foreground_double_click_restore_cursor(main_hwnd: int, target_hwnd: int, screen_x: int, screen_y: int) -> dict[str, Any]:
    user32 = _user32()
    original = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(original)):
        raise ctypes.WinError(ctypes.get_last_error())
    focus_succeeded = _focus_owned_window(main_hwnd, target_hwnd)
    try:
        if not user32.SetCursorPos(screen_x, screen_y):
            raise ctypes.WinError(ctypes.get_last_error())
        time.sleep(0.1)
        for _ in range(2):
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.08)
    finally:
        user32.SetCursorPos(original.x, original.y)
    return {'screen_point': [screen_x, screen_y], 'cursor_restored_to': [original.x, original.y], 'focus_succeeded': focus_succeeded}

def _foreground_click_restore_cursor(main_hwnd: int, target_hwnd: int, screen_x: int, screen_y: int) -> dict[str, Any]:
    user32 = _user32()
    original = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(original)):
        raise ctypes.WinError(ctypes.get_last_error())
    focus_succeeded = _focus_owned_window(main_hwnd, target_hwnd)
    try:
        if not user32.SetCursorPos(screen_x, screen_y):
            raise ctypes.WinError(ctypes.get_last_error())
        time.sleep(0.1)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        time.sleep(0.1)
    finally:
        user32.SetCursorPos(original.x, original.y)
    return {'screen_point': [screen_x, screen_y], 'cursor_restored_to': [original.x, original.y], 'focus_succeeded': focus_succeeded}

def _find_ocr_match(ocr: dict[str, Any], query: str, match_index: int=0) -> dict[str, Any]:
    normalized_query = re.sub('\\s+', '', query).casefold()
    if not normalized_query:
        raise ValueError('query must contain visible text')
    matches = []
    for index, text in enumerate(ocr.get('texts', [])):
        normalized_text = re.sub('\\s+', '', str(text)).casefold()
        if normalized_query not in normalized_text:
            continue
        boxes = ocr.get('boxes', [])
        if index >= len(boxes) or not boxes[index]:
            continue
        box = boxes[index]
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        matches.append({'ocr_index': index, 'text': str(text), 'score': float(ocr.get('scores', [0.0] * (index + 1))[index]), 'box': box, 'center': [sum(xs) / len(xs), sum(ys) / len(ys)]})
    if match_index < 0 or match_index >= len(matches):
        raise LookupError(f'OCR query {query!r} produced {len(matches)} matches; match_index={match_index}')
    return {'match_count': len(matches), 'selected': matches[match_index], 'matches': matches}

def _ocr_exact_records(ocr: dict[str, Any], expected: str) -> list[dict[str, Any]]:
    normalized_expected = re.sub('\\s+', '', expected).casefold()
    records = []
    for index, text in enumerate(ocr.get('texts', [])):
        if re.sub('\\s+', '', str(text)).casefold() != normalized_expected:
            continue
        boxes = ocr.get('boxes', [])
        if index >= len(boxes) or not boxes[index]:
            continue
        box = boxes[index]
        xs = [float(point[0]) for point in box]
        ys = [float(point[1]) for point in box]
        records.append({'ocr_index': index, 'text': str(text), 'score': float(ocr.get('scores', [0.0] * (index + 1))[index]), 'box': box, 'center': [sum(xs) / len(xs), sum(ys) / len(ys)]})
    return records

def _find_image_state_crop_value(ocr: dict[str, Any], image_state: int) -> dict[str, Any]:
    """Verify one exact value in an enlarged image-state ComboBox crop."""
    matches = _ocr_exact_records(ocr, str(image_state))
    if len(matches) != 1:
        raise RuntimeError(f'Image-state crop verification failed for {image_state}; found {len(matches)} values')
    return matches[0]

def _parse_window_preview_ocr(full_ocr: dict[str, Any], id_strip_ocr: dict[str, Any], *, id_strip_scale: float=4.0) -> list[dict[str, Any]]:
    """Merge full-panel and enlarged ID-strip OCR into ordered window entries."""
    candidates: list[dict[str, Any]] = []
    for source, ocr, y_divisor in (('full', full_ocr, 1.0), ('id_strip', id_strip_ocr, id_strip_scale)):
        for text, score, box in zip(ocr.get('texts', []), ocr.get('scores', []), ocr.get('boxes', [])):
            value = str(text).strip()
            if not re.fullmatch('\\d{4}', value):
                continue
            ys = [float(point[1]) / y_divisor for point in box]
            candidates.append({'display_id': value, 'window_id': int(value), 'center_y': sum(ys) / len(ys), 'score': float(score), 'source': source, 'format_rank': 2 if value.startswith('00') else 1 if value.startswith('0') else 0})
    clusters: list[list[dict[str, Any]]] = []
    for candidate in sorted(candidates, key=lambda item: item['center_y']):
        if not clusters or abs(candidate['center_y'] - clusters[-1][0]['center_y']) > 10.0:
            clusters.append([candidate])
        else:
            clusters[-1].append(candidate)
    rows = []
    for cluster in clusters:
        selected = max(cluster, key=lambda item: (item['format_rank'], item['score']))
        if selected['format_rank'] == 0 or selected['window_id'] > 1999:
            continue
        rows.append({'window_id': selected['window_id'], 'display_id': f"{selected['window_id']:04d}", 'center_y': round(sum((item['center_y'] for item in cluster)) / len(cluster), 2), 'id_ocr_sources': sorted({item['source'] for item in cluster})})
    full_items = []
    for text, score, box in zip(full_ocr.get('texts', []), full_ocr.get('scores', []), full_ocr.get('boxes', [])):
        ys = [float(point[1]) for point in box]
        full_items.append({'text': str(text).strip(), 'score': float(score), 'center_y': sum(ys) / len(ys)})
    for index, row in enumerate(rows):
        upper = rows[index + 1]['center_y'] if index + 1 < len(rows) else float('inf')
        labels = []
        for item in full_items:
            if not row['center_y'] < item['center_y'] < upper:
                continue
            if re.fullmatch('\\d{4}', item['text']) or not item['text']:
                continue
            if item['text'] not in labels:
                labels.append(item['text'])
        row['labels'] = labels
    return rows

def _summarize_native_controls(controls: list[dict[str, Any]]) -> dict[str, Any]:
    class_counts: dict[str, int] = {}
    titled = []
    control_ids = []
    for control in controls:
        class_name = control.get('class_name') or '<unknown>'
        class_counts[class_name] = class_counts.get(class_name, 0) + 1
        if control.get('title'):
            titled.append(control)
        if int(control.get('control_id', 0)) > 0:
            control_ids.append(control)
    return {'count': len(controls), 'visible_count': sum((bool(item.get('visible')) for item in controls)), 'enabled_count': sum((bool(item.get('enabled')) for item in controls)), 'class_counts': dict(sorted(class_counts.items(), key=lambda item: (-item[1], item[0]))), 'titled_controls': titled, 'controls_with_ids': control_ids}

def _close_known_startup_dialogs(pid: int) -> list[dict[str, Any]]:
    known_titles = {'软件更新': 'software_update', '恢复工程文件': 'restore_project', 'Software Update': 'software_update', 'Restore Project File': 'restore_project'}
    closed = []
    user32 = _user32()
    for window in _top_level_window_details(pid):
        kind = known_titles.get(window['title'])
        if window['class_name'] != '#32770' or not kind:
            continue
        user32.PostMessageW(window['handle'], WM_KEYDOWN, VK_ESCAPE, 0)
        user32.PostMessageW(window['handle'], WM_KEYUP, VK_ESCAPE, 0)
        user32.PostMessageW(window['handle'], WM_CLOSE, 0, 0)
        closed.append({'kind': kind, **window})
    if closed:
        time.sleep(0.5)
    return closed

def _wait_for_main_window(process, expected_filename: str, timeout: float, memory_limit_mb: int, min_available_memory_mb: int, samples: list[dict[str, Any]], notices: list[dict[str, Any]]) -> int:
    if __package__:from . import vendor_win
    else:import vendor_win
    launched=[Path(s) for s in process.cmdline()[1:] if Path(s).is_absolute() and Path(s).name.casefold()==expected_filename.casefold()]
    project=launched[0] if len(launched)==1 else None
    deadline = time.monotonic() + timeout
    matching_hwnd: int | None = None
    responsive_samples = 0
    user32 = _user32()
    class DialogOwner:
        pid=process.pid
        @staticmethod
        def post(handle,message):
            user32.PostMessageW(handle,message,0,0)
    state={"copy":project}
    while time.monotonic() < deadline:
        if not process.is_running():
            raise RuntimeError('EasyBuilder Pro exited while loading the project')
        _check_resources(process, memory_limit_mb, min_available_memory_mb, samples, 'load')
        notices.extend({"kind":kind} for kind in vendor_win.dismiss_notices(DialogOwner,state))
        for window in _top_level_window_details(process.pid):
            if window['class_name'] != '#32770':
                continue
            controls = _child_window_details(window['handle'])
            if not any(('找不到以下图库' in c['title'] or '找不到以下圖庫' in c['title'] for c in controls)):
                continue
            missing = [v.strip() for c in controls if c['class_name'] == 'Edit' for v in _control_text(c['handle']).splitlines() if v.strip().lower().endswith(('.flbx', '.flb', '.plb', '.plbx'))]
            notices.append({'kind': 'missing_graphics_library', 'files': missing, 'dialog': window['title']})
            raise FileNotFoundError('工程缺少原图库，未替换或删除：' + ('；'.join(missing) or '见编辑器图库提示'))
        matches = [hwnd for hwnd, title in _top_level_windows_for_pid(process.pid) if title.startswith('EasyBuilder Pro') and expected_filename.casefold() in title.casefold() and user32.IsWindowEnabled(hwnd) and (not user32.IsHungAppWindow(hwnd))]
        current = matches[0] if len(matches) == 1 else None
        responsive_samples = (responsive_samples + 1 if current == matching_hwnd else 1) if current else 0
        matching_hwnd = current
        if responsive_samples >= 2:
            user32.ShowWindow(current, SW_RESTORE)
            time.sleep(0.2)
            return current
        time.sleep(1.0)
    title = _window_title(user32, matching_hwnd) if matching_hwnd else None
    raise TimeoutError(f'Timed out loading project in EasyBuilder Pro; last title={title!r}')

def _check_resources(process, memory_limit_mb: int, min_available_memory_mb: int, samples: list[dict[str, Any]], phase: str) -> None:
    import psutil
    memory_mb = round(process.memory_info().rss / (1024 * 1024), 1)
    private_mb = round(getattr(process.memory_info(), 'private', process.memory_info().vms) / (1024 * 1024), 1)
    available_mb = round(psutil.virtual_memory().available / (1024 * 1024), 1)
    sample = {'time': datetime.now().isoformat(timespec='seconds'), 'phase': phase, 'working_set_mb': memory_mb, 'private_mb': private_mb, 'available_system_mb': available_mb}
    samples.append(sample)
    if memory_mb > memory_limit_mb:
        raise MemoryError(f'EasyBuilder Pro exceeded memory limit: {memory_mb:.1f} MB > {memory_limit_mb} MB')
    if available_mb < min_available_memory_mb and memory_mb > 1024:
        raise MemoryError(f'System available memory fell below safety limit: {available_mb:.1f} MB < {min_available_memory_mb} MB')

def _post_editor_command(main_hwnd: int, command_id: int) -> None:
    """Post one verified editor command through MFC's normal command routing."""
    allowed = {SELECT_ALL_OBJECTS_COMMAND_ID, OBJECT_PROPERTIES_COMMAND_ID, SAVE_PROJECT_COMMAND_ID, COPY_COMMAND_ID, PASTE_COMMAND_ID, NEXT_OBJECT_COMMAND_ID, MOVE_OBJECT_UP_COMMAND_ID, MOVE_OBJECT_DOWN_COMMAND_ID, MOVE_OBJECT_LEFT_COMMAND_ID, MOVE_OBJECT_RIGHT_COMMAND_ID, MACRO_EDITOR_COMMAND_ID, ADDRESS_TAG_LIBRARY_COMMAND_ID, FIND_REPLACE_ADDRESS_COMMAND_ID}
    if command_id not in allowed:
        raise ValueError(f'Editor command is not allowlisted: {command_id}')
    if not _user32().PostMessageW(main_hwnd, WM_COMMAND, command_id, 0):
        raise ctypes.WinError(ctypes.get_last_error())

def _post_key(hwnd: int, virtual_key: int) -> None:
    user32 = _user32()
    scan_code = int(user32.MapVirtualKeyW(virtual_key, 0))
    keydown_lparam = 1 | scan_code << 16
    keyup_lparam = keydown_lparam | 3221225472
    if not user32.PostMessageW(hwnd, WM_KEYDOWN, virtual_key, keydown_lparam):
        raise ctypes.WinError(ctypes.get_last_error())
    if not user32.PostMessageW(hwnd, WM_KEYUP, virtual_key, keyup_lparam):
        raise ctypes.WinError(ctypes.get_last_error())

def _focus_owned_window(main_hwnd: int, target_hwnd: int) -> bool:
    user32 = _user32()
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    current_thread = int(kernel32.GetCurrentThreadId())
    target_thread = int(user32.GetWindowThreadProcessId(target_hwnd, None))
    attached = False
    try:
        user32.ShowWindow(main_hwnd, SW_RESTORE)
        time.sleep(0.1)
        if current_thread != target_thread:
            if not user32.AttachThreadInput(current_thread, target_thread, True):
                raise ctypes.WinError(ctypes.get_last_error())
            attached = True
        user32.SetForegroundWindow(main_hwnd)
        user32.SetFocus(target_hwnd)
        return int(user32.GetFocus() or 0) == int(target_hwnd)
    finally:
        if attached:
            user32.AttachThreadInput(current_thread, target_thread, False)
_SELECT_PROPERTY_TAB = '\ndef select_property_tab(window, tabs, index):\n    import win32gui\n    if not 0 <= index < len(tabs):\n        raise RuntimeError(f"Dialog tab index {index} unavailable")\n    hwnd = int(window.handle)\n    tab = win32gui.FindWindowEx(hwnd, 0, "SysTabControl32", None) if win32gui.GetClassName(hwnd) == "#32770" else 0\n    if tab and win32gui.GetDlgCtrlID(tab) == 12320 and win32gui.GetParent(tab) == hwnd:\n        if win32gui.SendMessage(tab, 0x1304, 0, 0) == len(tabs):\n            if win32gui.SendMessage(tab, 0x130b, 0, 0) != index:\n                win32gui.SendMessage(hwnd, 0x400 + 101, index, 0)  # PSM_SETCURSEL\n            if win32gui.SendMessage(tab, 0x130b, 0, 0) == index:\n                return\n    item = tabs[index]\n    try:\n        if item.iface_selection_item.CurrentIsSelected:\n            return\n    except Exception:\n        pass\n    uia_defines.get_elem_interface(item.element_info.element, "LegacyIAccessible").DoDefaultAction()\n'

def _inspect_dialog_uia(dialog_hwnd: int, *, tab_index: int | None=None, timeout: float=20.0, memory_limit_mb: int=512, max_controls: int=512) -> dict[str, Any]:
    """Inspect one modal dialog through a bounded, out-of-process UIA traversal."""
    code = '\nimport json\nimport sys\nimport time\n\nfrom pywinauto import Desktop, uia_defines\n\nwindow = Desktop(backend="uia").window(handle=int(sys.argv[1]))\ntab_index = int(sys.argv[2])\nmax_controls = int(sys.argv[3])\n' + _SELECT_PROPERTY_TAB + '\ntabs = window.descendants(control_type="TabItem")\nif tab_index >= 0:\n    select_property_tab(window,tabs,tab_index)\n    time.sleep(0.75)\n\ndescendants = []\nif max_controls:\n    for control_type in ("Edit", "CheckBox", "RadioButton", "ComboBox", "Button"):\n        remaining = max_controls + 1 - len(descendants)\n        if remaining <= 0:\n            break\n        descendants.extend(window.descendants(control_type=control_type)[:remaining])\ncontrols = []\nfor item in descendants[:max_controls]:\n    info = item.element_info\n    rect = info.rectangle\n    row = {\n        "name": (info.name or "").strip(),\n        "control_type": info.control_type or "",\n        "automation_id": info.automation_id or "",\n        "class_name": info.class_name or "",\n        "rect": [rect.left, rect.top, rect.right, rect.bottom],\n        "enabled": bool(info.enabled),\n        "visible": bool(info.visible),\n    }\n    try:\n        row["value"] = item.iface_value.CurrentValue\n    except Exception:\n        pass\n    try:\n        row["toggle_state"] = int(item.iface_toggle.CurrentToggleState)\n    except Exception:\n        pass\n    try:\n        row["selected"] = bool(item.iface_selection_item.CurrentIsSelected)\n    except Exception:\n        pass\n    if row["control_type"] == "ComboBox":\n        try:\n            item.expand()\n            time.sleep(0.25)\n            options = item.descendants(control_type="ListItem")\n            if not options:\n                options = window.descendants(control_type="ListItem")\n            option_names = [\n                (option.element_info.name or "").strip() for option in options[:4096]\n            ]\n            row["option_count"] = len(options)\n            row["options"] = option_names\n            row["options_truncated"] = len(options) > 4096\n            row["current_option_indices"] = [\n                index\n                for index, name in enumerate(option_names)\n                if name == row.get("value", "")\n            ]\n        except Exception as exc:\n            row["options_error"] = f"{type(exc).__name__}: {exc}"\n        finally:\n            try:\n                item.collapse()\n            except Exception:\n                pass\n    controls.append(row)\n\nprint(json.dumps({\n    "tab_count": len(tabs),\n    "tabs": [(tab.element_info.name or "").strip() for tab in tabs],\n    "selected_tab_index": tab_index if tab_index >= 0 else None,\n    "controls": controls,\n    "truncated": len(descendants) > max_controls,\n}, ensure_ascii=True))\n'
    environment = os.environ.copy()
    environment['PYTHONUTF8'] = '1'
    process = subprocess.Popen([sys.executable, '-c', code, str(dialog_hwnd), str(-1 if tab_index is None else tab_index), str(max_controls)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace', env=environment, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    started = time.monotonic()
    peak_memory_mb = 0.0
    try:
        import psutil
        child = psutil.Process(process.pid)
        while process.poll() is None:
            if time.monotonic() - started > timeout:
                process.kill()
                process.wait(timeout=5.0)
                return {'controls': [], 'error': 'Dialog UIA process timed out'}
            try:
                processes = [child, *child.children(recursive=True)]
                memory_mb = sum((item.memory_info().rss for item in processes)) / (1024 * 1024)
                peak_memory_mb = max(peak_memory_mb, memory_mb)
                if memory_mb > memory_limit_mb:
                    process.kill()
                    process.wait(timeout=5.0)
                    return {'controls': [], 'error': f'Dialog UIA process exceeded memory limit: {memory_mb:.1f} MB > {memory_limit_mb} MB'}
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                pass
            time.sleep(0.1)
        stdout, stderr = process.communicate(timeout=5.0)
        if process.returncode != 0:
            return {'controls': [], 'error': stderr.strip()[-1000:]}
        value = json.loads(stdout.strip().splitlines()[-1])
        value['peak_memory_mb'] = round(peak_memory_mb, 1)
        return value
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError) as exc:
        if process.poll() is None:
            process.kill()
        return {'controls': [], 'error': f'Dialog UIA process failed: {type(exc).__name__}: {exc}'}

def _validate_property_edits(edits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not 1 <= len(edits) <= 32:
        raise ValueError('property_edits must contain between 1 and 32 items')
    normalized: list[dict[str, Any]] = []
    allowed_selector_keys = {'name', 'automation_id', 'control_type', 'class_name', 'occurrence', 'expected_match_count'}
    allowed_edit_keys = {'selector', 'action', 'value', 'expected_option_count', 'expected_current_index'}
    for index, edit in enumerate(edits, start=1):
        if not isinstance(edit, dict):
            raise ValueError(f'property_edits item {index} must be an object')
        unknown_edit_keys = set(edit) - allowed_edit_keys
        if unknown_edit_keys:
            raise ValueError(f'property_edits item {index} has unsupported keys: {sorted(unknown_edit_keys)}')
        selector = edit.get('selector')
        if not isinstance(selector, dict):
            raise ValueError(f'property_edits item {index} requires a selector object')
        unknown = set(selector) - allowed_selector_keys
        if unknown:
            raise ValueError(f'property_edits item {index} has unsupported selector keys: {sorted(unknown)}')
        has_named_identity = bool(str(selector.get('name', '')).strip()) or bool(str(selector.get('automation_id', '')).strip())
        has_bounded_occurrence = selector.get('occurrence') is not None and selector.get('expected_match_count') is not None
        if not has_named_identity and (not has_bounded_occurrence):
            raise ValueError(f'property_edits item {index} selector requires name, automation_id, or occurrence plus expected_match_count')
        if not str(selector.get('control_type', '')).strip():
            raise ValueError(f'property_edits item {index} selector requires control_type')
        control_type = str(selector['control_type'])
        occurrence = selector.get('occurrence')
        if occurrence is not None and (not isinstance(occurrence, int) or occurrence < 0):
            raise ValueError(f'property_edits item {index} selector occurrence must be a non-negative integer')
        expected_match_count = selector.get('expected_match_count')
        if expected_match_count is not None and (not isinstance(expected_match_count, int) or expected_match_count < 1):
            raise ValueError(f'property_edits item {index} selector expected_match_count must be positive')
        action = str(edit.get('action', '')).strip()
        if action not in {'set_value', 'set_toggle', 'set_selected', 'select', 'select_index'}:
            raise ValueError(f'property_edits item {index} action must be set_value, set_toggle, set_selected, select, or select_index')
        if 'value' not in edit:
            raise ValueError(f'property_edits item {index} requires value')
        value = edit['value']
        if action == 'set_toggle' and (not (isinstance(value, bool) or value in {0, 1})):
            raise ValueError(f'property_edits item {index} set_toggle value must be boolean')
        if action == 'set_selected' and value is not True:
            raise ValueError(f'property_edits item {index} set_selected value must be true')
        if action in {'set_value', 'select'} and (not isinstance(value, (str, int, float))):
            raise ValueError(f'property_edits item {index} {action} value must be a string or number')
        if action == 'select_index' and (not isinstance(value, int) or isinstance(value, bool) or value < 0):
            raise ValueError(f'property_edits item {index} select_index value must be a non-negative integer')
        expected_option_count = edit.get('expected_option_count')
        if expected_option_count is not None and (not isinstance(expected_option_count, int) or isinstance(expected_option_count, bool) or expected_option_count < 1):
            raise ValueError(f'property_edits item {index} expected_option_count must be positive')
        expected_current_index = edit.get('expected_current_index')
        if expected_current_index is not None and (not isinstance(expected_current_index, int) or isinstance(expected_current_index, bool) or expected_current_index < 0):
            raise ValueError(f'property_edits item {index} expected_current_index must be a non-negative integer')
        if action not in {'select', 'select_index'} and (expected_option_count is not None or expected_current_index is not None):
            raise ValueError(f'property_edits item {index} option guards require select or select_index')
        expected_control_types = {'set_value': {'Edit'}, 'set_toggle': {'CheckBox'}, 'set_selected': {'RadioButton'}, 'select': {'ComboBox'}, 'select_index': {'ComboBox'}}
        if control_type not in expected_control_types[action]:
            raise ValueError(f'property_edits item {index} action {action} does not support control_type {control_type}')
        normalized_edit = {'selector': {key: selector[key] for key in allowed_selector_keys if key in selector and selector[key] is not None}, 'action': action, 'value': value}
        if expected_option_count is not None:
            normalized_edit['expected_option_count'] = expected_option_count
        if expected_current_index is not None:
            normalized_edit['expected_current_index'] = expected_current_index
        normalized.append(normalized_edit)
    return normalized

def _edit_dialog_uia(dialog_hwnd: int, tab_index: int, edits: list[dict[str, Any]], *, timeout: float=30.0, memory_limit_mb: int=512) -> dict[str, Any]:
    """Apply exact, verified UIA value/toggle/selection edits to one property tab."""
    normalized = _validate_property_edits(edits)
    code = '\nimport json\nimport sys\nimport time\nimport ctypes\nfrom ctypes import wintypes\n\nfrom pywinauto import Desktop, uia_defines\n\nwindow = Desktop(backend="uia").window(handle=int(sys.argv[1]))\ntab_index = int(sys.argv[2])\nedits = json.loads(sys.argv[3])\n' + _SELECT_PROPERTY_TAB + '\ntabs = window.descendants(control_type="TabItem")\nselect_property_tab(window,tabs,tab_index)\ntime.sleep(0.5)\n\ndef descriptor(item):\n    info = item.element_info\n    return {\n        "name": (info.name or "").strip(),\n        "control_type": info.control_type or "",\n        "automation_id": info.automation_id or "",\n        "class_name": info.class_name or "",\n    }\n\ndef state(item):\n    value = descriptor(item)\n    try:\n        value["value"] = item.iface_value.CurrentValue\n    except Exception:\n        pass\n    try:\n        value["toggle_state"] = int(item.iface_toggle.CurrentToggleState)\n    except Exception:\n        pass\n    try:\n        value["selected"] = bool(item.iface_selection_item.CurrentIsSelected)\n    except Exception:\n        pass\n    return value\n\ndef combo_options(item):\n    item.expand()\n    time.sleep(0.35)\n    options = item.descendants(control_type="ListItem")\n    if not options:\n        options = window.descendants(control_type="ListItem")\n    if len(options) > 4096:\n        raise RuntimeError(f"ComboBox option count out of range: {len(options)}")\n    names = [(option.element_info.name or "").strip() for option in options]\n    try:\n        current_value = item.iface_value.CurrentValue\n    except Exception:\n        current_value = ""\n    current_indices = [\n        index for index, name in enumerate(names) if name == current_value\n    ]\n    return options, names, current_value, current_indices\n\nresults = []\nfor edit_index, edit in enumerate(edits, start=1):\n    selector = edit["selector"]\n    controls = window.descendants(control_type=selector["control_type"])\n    matches = []\n    for item in controls:\n        row = descriptor(item)\n        if all(\n            str(row.get(key, "")) == str(expected)\n            for key, expected in selector.items()\n            if key not in {"occurrence", "expected_match_count"}\n        ):\n            matches.append(item)\n    expected_match_count = selector.get("expected_match_count")\n    if expected_match_count is not None and len(matches) != int(expected_match_count):\n        raise RuntimeError(\n            f"Edit {edit_index} selector matched {len(matches)} controls; "\n            f"expected_match_count is {expected_match_count}"\n        )\n    occurrence = selector.get("occurrence")\n    if occurrence is None:\n        if len(matches) != 1:\n            raise RuntimeError(\n                f"Edit {edit_index} selector matched {len(matches)} controls; expected exactly one"\n            )\n        item = matches[0]\n        selected_occurrence = 0\n    else:\n        selected_occurrence = int(occurrence)\n        if selected_occurrence >= len(matches):\n            raise RuntimeError(\n                f"Edit {edit_index} occurrence {selected_occurrence} is unavailable; "\n                f"selector matched {len(matches)} controls"\n            )\n        item = matches[selected_occurrence]\n    before = state(item)\n    action = edit["action"]\n    requested = edit["value"]\n    if action == "set_value":\n        item.iface_value.SetValue(str(requested))\n    elif action == "set_toggle":\n        target = 1 if bool(requested) else 0\n        for _ in range(3):\n            current = int(item.iface_toggle.CurrentToggleState)\n            if current == target:\n                break\n            item.iface_toggle.Toggle()\n            time.sleep(0.15)\n        if int(item.iface_toggle.CurrentToggleState) != target:\n            raise RuntimeError(f"Edit {edit_index} toggle verification failed")\n    elif action == "set_selected":\n        item.iface_selection_item.Select()\n    elif action in {"select", "select_index"}:\n        options, option_names, current_value, current_indices = combo_options(item)\n        selection_routes = []\n        expected_option_count = edit.get("expected_option_count")\n        if expected_option_count is not None and len(options) != int(expected_option_count):\n            raise RuntimeError(\n                f"Edit {edit_index} option count is {len(options)}; "\n                f"expected {expected_option_count}"\n            )\n        expected_current_index = edit.get("expected_current_index")\n        if expected_current_index is not None and current_indices != [\n            int(expected_current_index)\n        ]:\n            raise RuntimeError(\n                f"Edit {edit_index} current option indices are {current_indices}; "\n                f"expected [{expected_current_index}]"\n            )\n        if action == "select_index":\n            target_index = int(requested)\n            if target_index >= len(options):\n                raise RuntimeError(\n                    f"Edit {edit_index} target option index {target_index} is unavailable; "\n                    f"found {len(options)} options"\n                )\n            option_matches = [options[target_index]]\n            target_text = option_names[target_index]\n        else:\n            target_text = str(requested)\n            target_index = None\n            option_matches = [\n                option\n                for option in options\n                if (option.element_info.name or "").strip() == target_text\n            ]\n        if len(option_matches) != 1:\n            raise RuntimeError(\n                f"Edit {edit_index} selection {target_text!r} matched "\n                f"{len(option_matches)} list items"\n            )\n        selected_option = option_matches[0]\n        try:\n            item.select(target_index if target_index is not None else target_text)\n            selection_routes.append("combobox_select")\n        except Exception:\n            pass\n        time.sleep(0.2)\n        try:\n            selected_value = item.iface_value.CurrentValue\n        except Exception:\n            selected_value = ""\n        if selected_value != target_text:\n            selected_option.select()\n            selection_routes.append("listitem_select")\n            time.sleep(0.2)\n        try:\n            selected_value = item.iface_value.CurrentValue\n        except Exception:\n            selected_value = ""\n        if selected_value != target_text:\n            try:\n                selected_option.iface_invoke.Invoke()\n                selection_routes.append("listitem_invoke")\n                time.sleep(0.2)\n            except Exception:\n                pass\n        try:\n            selected_value = item.iface_value.CurrentValue\n        except Exception:\n            selected_value = ""\n        if selected_value != target_text:\n            try:\n                option_legacy = uia_defines.get_elem_interface(\n                    selected_option.element_info.element,\n                    "LegacyIAccessible",\n                )\n                option_legacy.DoDefaultAction()\n                selection_routes.append("legacy_default_action")\n                time.sleep(0.2)\n            except Exception:\n                pass\n        try:\n            selected_value = item.iface_value.CurrentValue\n        except Exception:\n            selected_value = ""\n        if selected_value != target_text and target_index is not None:\n            item.set_focus()\n            item.type_keys(\n                "{HOME}" + ("{DOWN}" * target_index) + "{ENTER}",\n                pause=0.03,\n                set_foreground=False,\n            )\n            selection_routes.append("combobox_index_keys")\n            time.sleep(0.3)\n        try:\n            selected_value = item.iface_value.CurrentValue\n        except Exception:\n            selected_value = ""\n        if selected_value != target_text and target_index is not None:\n            item.expand()\n            time.sleep(0.25)\n            click_options = item.descendants(control_type="ListItem")\n            if not click_options:\n                click_options = window.descendants(control_type="ListItem")\n            if len(click_options) != len(option_names):\n                raise RuntimeError(\n                    f"Edit {edit_index} option count changed before click: "\n                    f"{len(option_names)} -> {len(click_options)}"\n                )\n            point = wintypes.POINT()\n            user32 = ctypes.WinDLL("user32", use_last_error=True)\n            if not user32.GetCursorPos(ctypes.byref(point)):\n                raise ctypes.WinError(ctypes.get_last_error())\n            try:\n                click_options[target_index].click_input()\n                selection_routes.append("listitem_click_input")\n                time.sleep(0.3)\n            finally:\n                user32.SetCursorPos(point.x, point.y)\n        try:\n            item.collapse()\n        except Exception:\n            pass\n    time.sleep(0.25)\n    after = state(item)\n    if action == "set_value" and str(after.get("value", "")) != str(requested):\n        raise RuntimeError(\n            f"Edit {edit_index} value verification failed: {after.get(\'value\')!r}"\n        )\n    if action == "set_toggle" and int(after.get("toggle_state", -1)) != (\n        1 if bool(requested) else 0\n    ):\n        raise RuntimeError(f"Edit {edit_index} toggle verification failed")\n    if action == "set_selected" and not bool(after.get("selected", False)):\n        raise RuntimeError(f"Edit {edit_index} selection verification failed")\n    if action in {"select", "select_index"} and str(after.get("value", "")) != target_text:\n        selected_names = []\n        for option in item.descendants(control_type="ListItem"):\n            try:\n                if option.iface_selection_item.CurrentIsSelected:\n                    selected_names.append((option.element_info.name or "").strip())\n            except Exception:\n                pass\n        raise RuntimeError(\n            f"Edit {edit_index} selection verification failed: "\n            f"value={after.get(\'value\')!r}, selected={selected_names!r}"\n        )\n    result = {\n        "index": edit_index,\n        "selector": selector,\n        "selected_occurrence": selected_occurrence,\n        "action": action,\n        "requested": requested,\n        "before": before,\n        "after": after,\n    }\n    if action in {"select", "select_index"}:\n        result["option_count"] = len(option_names)\n        result["before_current_indices"] = current_indices\n        result["target_index"] = target_index\n        result["target_text"] = target_text\n        result["selection_routes"] = selection_routes\n    results.append(result)\n\nprint(json.dumps({\n    "tab_count": len(tabs),\n    "tabs": [(tab.element_info.name or "").strip() for tab in tabs],\n    "selected_tab_index": tab_index,\n    "edits": results,\n}, ensure_ascii=True))\n'
    environment = os.environ.copy()
    environment['PYTHONUTF8'] = '1'
    process = subprocess.Popen([sys.executable, '-c', code, str(dialog_hwnd), str(tab_index), json.dumps(normalized, ensure_ascii=True, separators=(',', ':'))], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace', env=environment, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    started = time.monotonic()
    peak_memory_mb = 0.0
    try:
        import psutil
        child = psutil.Process(process.pid)
        while process.poll() is None:
            if time.monotonic() - started > timeout:
                process.kill()
                process.wait(timeout=5.0)
                return {'edits': [], 'error': 'Dialog UIA edit process timed out'}
            try:
                processes = [child, *child.children(recursive=True)]
                memory_mb = sum((item.memory_info().rss for item in processes)) / (1024 * 1024)
                peak_memory_mb = max(peak_memory_mb, memory_mb)
                if memory_mb > memory_limit_mb:
                    process.kill()
                    process.wait(timeout=5.0)
                    return {'edits': [], 'error': f'Dialog UIA edit process exceeded memory limit: {memory_mb:.1f} MB > {memory_limit_mb} MB'}
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                pass
            time.sleep(0.1)
        stdout, stderr = process.communicate(timeout=5.0)
        if process.returncode != 0:
            return {'edits': [], 'error': stderr.strip()[-2000:]}
        value = json.loads(stdout.strip().splitlines()[-1])
        value['peak_memory_mb'] = round(peak_memory_mb, 1)
        return value
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError, IndexError) as exc:
        if process.poll() is None:
            process.kill()
        return {'edits': [], 'error': f'Dialog UIA edit process failed: {type(exc).__name__}: {exc}'}

def _capture_window(hwnd: int, output_path: Path, timeout: float=10.0) -> str | None:
    return _guard.capture(hwnd, output_path, timeout)

def _close_owned_process(process, main_hwnd: int | None, grace_seconds: float=5.0) -> bool:
    forced = False
    if process.is_running() and main_hwnd:
        _user32().PostMessageW(main_hwnd, WM_CLOSE, 0, 0)
    try:
        process.wait(timeout=grace_seconds)
    except Exception:
        if process.is_running():
            forced = True
            process.terminate()
            try:
                process.wait(timeout=3.0)
            except Exception:
                process.kill()
    return forced

def _running_easybuilder_processes(executable_path: Path) -> list[dict[str, Any]]:
    return []

def clone_or_delete_easybuilder_text_object(project_path: Path, out_dir: Path, query: str, action: str, *, property_verify_text: str, expected_object_count_before: int, expected_ocr_match_count: int=1, match_index: int=0, window_id: int | None=None, window_max_pages: int=16, confirm_delete: bool=False, use_foreground_input: bool=False, clone_move_x: int=0, clone_move_y: int=0, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Clone or delete one OCR-verified visible text object on a guarded copy."""
    _require_windows()
    import psutil
    from collections import Counter
    from PIL import Image
    query = str(query).strip()
    action = str(action).strip().lower()
    property_verify_text = str(property_verify_text).strip()
    if not query:
        raise ValueError('query must contain visible text')
    if action not in {'clone', 'delete'}:
        raise ValueError('action must be one of: clone, delete')
    if len(property_verify_text) < 3 or property_verify_text not in query:
        raise ValueError('property_verify_text must be a substring of query with at least 3 characters')
    if expected_object_count_before < 1:
        raise ValueError('expected_object_count_before must be at least 1')
    if expected_ocr_match_count < 1:
        raise ValueError('expected_ocr_match_count must be at least 1')
    if match_index < 0 or match_index >= expected_ocr_match_count:
        raise ValueError('match_index must identify one expected OCR match')
    if window_id is not None and (not 0 <= window_id <= 1999):
        raise ValueError('window_id must be between 0 and 1999')
    if not 1 <= window_max_pages <= 64:
        raise ValueError('window_max_pages must be between 1 and 64')
    if action == 'delete' and (not confirm_delete):
        raise ValueError('delete requires confirm_delete=True')
    if not -500 <= clone_move_x <= 500 or not -500 <= clone_move_y <= 500:
        raise ValueError('clone_move_x and clone_move_y must be between -500 and 500')
    if action == 'clone' and (not (clone_move_x or clone_move_y)):
        raise ValueError('clone requires a non-zero clone_move_x or clone_move_y to prevent overlap')
    if action == 'delete' and (clone_move_x or clone_move_y):
        raise ValueError('clone movement is only valid when action is clone')
    if action == 'clone' and expected_ocr_match_count != 1:
        raise ValueError('clone movement verification requires expected_ocr_match_count=1')
    if not use_foreground_input:
        raise ValueError('Single-object clone/delete requires use_foreground_input=True for an OCR-targeted selection with cursor restoration')
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    if memory_limit_mb < 512:
        raise ValueError('memory_limit_mb must be at least 512')
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated object clone/delete. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{_base_project_stem(project_path)}.text_object_{action}_{timestamp}{project_path.suffix.lower()}'
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    result_path = out_dir / f'{project_copy.stem}.{action}.json'
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'query': query, 'action': action, 'property_verify_text': property_verify_text, 'expected_object_count_before': expected_object_count_before, 'expected_ocr_match_count': expected_ocr_match_count, 'match_index': match_index, 'window_id': window_id, 'clone_move': {'x': clone_move_x, 'y': clone_move_y}, 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'resource_samples': [], 'notices': [], 'interaction': 'foreground OCR selection with cursor restoration, property-dialog OCR confirmation, exact count delta, save, and reopen verification'}
    process = None
    main_hwnd: int | None = None
    error: str | None = None

    def wait_for_dialog(existing: set[int], phase: str) -> dict[str, Any]:
        deadline = time.monotonic() + dialog_timeout
        while time.monotonic() < deadline:
            _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], phase)
            candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing and item['class_name'] == '#32770']
            if candidates:
                return candidates[-1]
            time.sleep(0.2)
        raise TimeoutError(f'No {phase} dialog appeared within {dialog_timeout} seconds')

    def close_dialog(dialog_hwnd: int) -> None:
        try:
            _click_native_button(_child_by_control_id(dialog_hwnd, 2, visible_only=True)['handle'])
        except LookupError:
            _user32().PostMessageW(dialog_hwnd, WM_CLOSE, 0, 0)
        deadline = time.monotonic() + dialog_timeout
        while _user32().IsWindow(dialog_hwnd) and time.monotonic() < deadline:
            time.sleep(0.1)
        if _user32().IsWindow(dialog_hwnd):
            raise TimeoutError(f'Dialog {dialog_hwnd} did not close')

    def active_view() -> dict[str, Any]:
        views = [item for item in _child_window_details(main_hwnd) if item['class_name'] == 'AfxFrameOrView140u' and item['visible'] and (window_id is None or re.match(f'^{window_id}\\s+-\\s+', item['title']))]
        if len(views) != 1:
            raise RuntimeError(f'Expected one visible EasyBuilder screen view, found {len(views)}')
        return views[0]

    def activate_requested_window(phase: str) -> dict[str, Any]:
        if window_id is None:
            return {'window_id': None, 'view': active_view(), 'already_open': True}
        return _activate_easybuilder_window_by_id(main_hwnd, process, window_id, out_dir, f'{project_copy.stem}.{phase}', max_pages=window_max_pages, dialog_timeout=dialog_timeout, memory_limit_mb=memory_limit_mb, min_available_memory_mb=min_available_memory_mb, resource_samples=result['resource_samples'])

    def count_objects(phase: str) -> tuple[int, list[str]]:
        last_error: Exception | None = None
        for attempt in range(1, 4):
            view = active_view()
            _focus_owned_window(main_hwnd, view['handle'])
            time.sleep(0.3)
            existing = {item['handle'] for item in _top_level_window_details(process.pid)}
            _post_editor_command(main_hwnd, SELECT_ALL_OBJECTS_COMMAND_ID)
            time.sleep(0.4)
            _post_editor_command(main_hwnd, OBJECT_PROPERTIES_COMMAND_ID)
            try:
                dialog = wait_for_dialog(existing, f'{phase}_selected_objects_attempt_{attempt}')
            except TimeoutError as exc:
                last_error = exc
                continue
            items = _listbox_items(_child_by_control_id(dialog['handle'], 1343)['handle'])
            close_dialog(dialog['handle'])
            result.setdefault('object_count_attempts', {}).setdefault(phase, attempt)
            return (len(items), items)
        raise TimeoutError(f'Could not count EasyBuilder objects during {phase} after 3 attempts: {last_error}')

    def open_project(path: Path, phase: str) -> tuple[Any, int]:
        popen = subprocess.Popen([str(executable_path), str(path)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        owned_process = psutil.Process(popen.pid)
        owned_main = _wait_for_main_window(owned_process, path.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        time.sleep(2.0)
        _check_resources(owned_process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], phase)
        return (owned_process, owned_main)
    try:
        process, main_hwnd = open_project(project_copy, 'initial_open')
        result['window_activation'] = activate_requested_window('initial')
        view = result['window_activation']['view']
        count_before, ids_before = count_objects('before')
        result['object_count_before'] = count_before
        if count_before != expected_object_count_before:
            raise RuntimeError(f'Object-count precondition failed: expected={expected_object_count_before}, actual={count_before}')
        _post_key(view['handle'], VK_ESCAPE)
        time.sleep(0.4)
        editor_path = out_dir / f'{project_copy.stem}.target.png'
        if not _capture_window(main_hwnd, editor_path):
            raise RuntimeError('Could not capture EasyBuilder editor for target selection')
        editor_ocr = read_image_text(editor_path)
        if editor_ocr.get('error'):
            raise RuntimeError(f"Target OCR failed: {editor_ocr['error']}")
        match = _find_ocr_match(editor_ocr, query, match_index)
        if match['match_count'] != expected_ocr_match_count:
            raise RuntimeError(f"OCR match-count precondition failed: expected={expected_ocr_match_count}, actual={match['match_count']}")
        main_rect = _window_rect(main_hwnd)
        with Image.open(editor_path) as image:
            scale_x = image.width / (main_rect[2] - main_rect[0])
            scale_y = image.height / (main_rect[3] - main_rect[1])
        center_x, center_y = match['selected']['center']
        screen_point = [round(main_rect[0] + center_x / scale_x), round(main_rect[1] + center_y / scale_y)]
        existing = {item['handle'] for item in _top_level_window_details(process.pid)}
        foreground_input = _foreground_double_click_restore_cursor(main_hwnd, view['handle'], screen_point[0], screen_point[1])
        property_dialog = wait_for_dialog(existing, 'target_property')
        if property_dialog['title'] != '文字/批注的属性':
            raise RuntimeError(f"Unexpected target property dialog: {property_dialog['title']!r}")
        property_path = out_dir / f'{project_copy.stem}.target_property.png'
        if not _capture_window(property_dialog['handle'], property_path):
            raise RuntimeError('Could not capture target property dialog')
        property_ocr = read_image_text(property_path)
        if property_ocr.get('error'):
            raise RuntimeError(f"Property OCR failed: {property_ocr['error']}")
        property_match = _find_ocr_match(property_ocr, property_verify_text)
        if property_match['match_count'] != 1:
            raise RuntimeError(f"Property text verification failed: expected one {property_verify_text!r}, found {property_match['match_count']}")
        close_dialog(property_dialog['handle'])
        result['target_verification'] = {'editor_screenshot_path': str(editor_path), 'editor_ocr_match': match['selected'], 'property_dialog_title': property_dialog['title'], 'property_screenshot_path': str(property_path), 'property_ocr_match': property_match['selected'], 'screen_point': screen_point, 'foreground_input': foreground_input}
        if action == 'clone':
            _post_editor_command(main_hwnd, COPY_COMMAND_ID)
            time.sleep(0.4)
            _post_editor_command(main_hwnd, PASTE_COMMAND_ID)
            time.sleep(1.0)
            movement_commands = [MOVE_OBJECT_RIGHT_COMMAND_ID if clone_move_x > 0 else MOVE_OBJECT_LEFT_COMMAND_ID] * abs(clone_move_x)
            movement_commands.extend([MOVE_OBJECT_DOWN_COMMAND_ID if clone_move_y > 0 else MOVE_OBJECT_UP_COMMAND_ID] * abs(clone_move_y))
            for index, command_id in enumerate(movement_commands, start=1):
                _send_message_timeout(main_hwnd, WM_COMMAND, command_id, 0, timeout_ms=3000)
                if index % 100 == 0:
                    _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], 'move_cloned_object')
            if movement_commands:
                time.sleep(0.75)
        else:
            _post_key(view['handle'], VK_DELETE)
        time.sleep(1.0)
        action_screenshot = out_dir / f'{project_copy.stem}.after_{action}.png'
        if not _capture_window(main_hwnd, action_screenshot):
            raise RuntimeError(f'Could not capture editor after {action}')
        result['action_screenshot_path'] = str(action_screenshot)
        if action == 'clone' and (clone_move_x or clone_move_y):
            action_ocr = read_image_text(action_screenshot)
            if action_ocr.get('error'):
                raise RuntimeError(f"Clone movement OCR failed: {action_ocr['error']}")
            action_matches = _find_ocr_match(action_ocr, query)
            if action_matches['match_count'] != 2:
                raise RuntimeError(f"Clone movement verification requires two visible target texts; found {action_matches['match_count']}")
            original_center = match['selected']['center']
            ordered = sorted(action_matches['matches'], key=lambda item: (item['center'][0] - original_center[0]) ** 2 + (item['center'][1] - original_center[1]) ** 2)
            persisted_original = ordered[0]['center']
            clone_center = ordered[1]['center']
            delta_x = clone_center[0] - persisted_original[0]
            delta_y = clone_center[1] - persisted_original[1]
            minimum_x = abs(clone_move_x) * scale_x * 0.5
            minimum_y = abs(clone_move_y) * scale_y * 0.5
            if clone_move_x and (abs(delta_x) < minimum_x or (delta_x > 0) != (clone_move_x > 0)):
                raise RuntimeError(f'Clone X movement verification failed: requested={clone_move_x}, observed_image_delta={delta_x:.1f}, minimum={minimum_x:.1f}')
            if clone_move_y and (abs(delta_y) < minimum_y or (delta_y > 0) != (clone_move_y > 0)):
                raise RuntimeError(f'Clone Y movement verification failed: requested={clone_move_y}, observed_image_delta={delta_y:.1f}, minimum={minimum_y:.1f}')
            result['clone_movement_verification'] = {'original_center': persisted_original, 'clone_center': clone_center, 'observed_image_delta': {'x': delta_x, 'y': delta_y}, 'minimum_image_delta': {'x': minimum_x, 'y': minimum_y}}
        count_after, ids_after = count_objects('after_action')
        expected_after = count_before + (1 if action == 'clone' else -1)
        result['object_count_after_action'] = count_after
        result['expected_object_count_after'] = expected_after
        before_counter = Counter(ids_before)
        after_counter = Counter(ids_after)
        added = list((after_counter - before_counter).elements())
        removed = list((before_counter - after_counter).elements())
        result['object_id_delta'] = {'added': added, 'removed': removed}
        if count_after != expected_after:
            raise RuntimeError(f'Single-object {action} count guard failed: before={count_before}, after={count_after}, expected={expected_after}')
        if action == 'clone' and (len(added) != 1 or removed):
            raise RuntimeError(f'Clone ID-delta guard failed: added={added}, removed={removed}')
        if action == 'delete' and (len(removed) != 1 or added):
            raise RuntimeError(f'Delete ID-delta guard failed: added={added}, removed={removed}')
        _post_editor_command(main_hwnd, SAVE_PROJECT_COMMAND_ID)
        save_deadline = time.monotonic() + dialog_timeout
        stable_samples = 0
        last_hash = copy_hash_before
        while time.monotonic() < save_deadline:
            current_hash = _sha256(project_copy)
            if current_hash != copy_hash_before and current_hash == last_hash:
                stable_samples += 1
            else:
                stable_samples = 0
            if stable_samples >= 2:
                break
            last_hash = current_hash
            time.sleep(0.5)
        saved_hash = _sha256(project_copy)
        if saved_hash == copy_hash_before:
            raise RuntimeError(f'Verified {action} did not change the saved project copy')
        result['saved_copy_sha256'] = saved_hash
        result['first_cleanup_forced'] = _close_owned_process(process, main_hwnd)
        process = None
        main_hwnd = None
        process, main_hwnd = open_project(project_copy, 'reopen')
        result['reopen_window_activation'] = activate_requested_window('reopen')
        reopen_count, _reopen_ids = count_objects('reopen')
        result['reopen_object_count'] = reopen_count
        if reopen_count != expected_after:
            raise RuntimeError(f'Reopen {action} verification failed: expected={expected_after}, actual={reopen_count}')
        if _sha256(project_copy) != saved_hash:
            raise RuntimeError('Read-only reopen changed the saved project copy')
        result['ok'] = True
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        if process is not None:
            result['forced_cleanup'] = _close_owned_process(process, main_hwnd)
        result['source_sha256_after'] = _sha256(project_path)
        result['copy_sha256_after'] = _sha256(project_copy)
        result['source_unchanged'] = result['source_sha256_after'] == source_hash_before
        result['copy_changed'] = result['copy_sha256_after'] != copy_hash_before
        result['ok'] = bool(result['ok'] and result['source_unchanged'])
        if error:
            result['error'] = error
        samples = result.pop('resource_samples', [])
        if samples:
            result['resource_summary'] = {'sample_count': len(samples), 'peak_working_set_mb': max((item['working_set_mb'] for item in samples)), 'peak_private_mb': max((item['private_mb'] for item in samples)), 'minimum_available_system_mb': min((item['available_system_mb'] for item in samples))}
        result['result_path'] = str(result_path)
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result

def _activate_easybuilder_window_by_id(main_hwnd: int, process, window_id: int, out_dir: Path, artifact_prefix: str, *, max_pages: int, dialog_timeout: float, memory_limit_mb: int, min_available_memory_mb: int, resource_samples: list[dict[str, Any]]) -> dict[str, Any]:
    from PIL import Image
    import win32con
    import win32gui

    def matching_views() -> list[dict[str, Any]]:
        return [item for item in _child_window_details(main_hwnd) if item['class_name'] == 'AfxFrameOrView140u' and item['visible'] and re.match(f'^{window_id}\\s+-\\s+', item['title'])]
    views = matching_views()
    if views:
        view = max(views, key=lambda item: (item['rect'][2] - item['rect'][0]) * (item['rect'][3] - item['rect'][1]))
        focus_succeeded = _focus_owned_window(main_hwnd, view['handle'])
        foreground_input = None
        if not focus_succeeded:
            foreground_input = _foreground_click_restore_cursor(main_hwnd, view['handle'], view['rect'][0] + 200, view['rect'][1] + 200)
        return {'window_id': window_id, 'title': view['title'], 'view': view, 'already_open': True, 'focus_succeeded': focus_succeeded, 'foreground_input': foreground_input, 'preview_pages': []}
    controls = _child_window_details(main_hwnd)
    panes = [item for item in controls if item['control_id'] in {2282, 2287, 2288}]
    active_panes = [item for item in panes if item['visible']]
    if len(active_panes) != 1:
        raise RuntimeError(f'Expected one active left pane, found {len(active_panes)}')
    pane_input = None
    if active_panes[0]['control_id'] != 2288:
        pane = active_panes[0]
        pane_input = _foreground_click_restore_cursor(main_hwnd, main_hwnd, pane['rect'][0] + 125, pane['rect'][3] + 12)
        time.sleep(1.0)
    controls = _child_window_details(main_hwnd)
    preview_matches = [item for item in controls if item['control_id'] == 2288 and item['visible']]
    if len(preview_matches) != 1:
        raise RuntimeError(f'Expected one visible Window Preview pane, found {len(preview_matches)}')
    preview = preview_matches[0]
    content_matches = [item for item in controls if item['control_id'] == 1 and item['class_name'] == 'AfxWnd140u' and item['visible'] and (item['rect'][0] >= preview['rect'][0]) and (item['rect'][1] >= preview['rect'][1]) and (item['rect'][2] <= preview['rect'][2]) and (item['rect'][3] <= preview['rect'][3])]
    if not content_matches:
        raise RuntimeError('Could not locate the native Window Preview content control')
    preview_content = max(content_matches, key=lambda item: (item['rect'][2] - item['rect'][0]) * (item['rect'][3] - item['rect'][1]))
    scrollbars = [item for item in controls if item['class_name'] == 'ScrollBar' and item['control_id'] == 6 and item['visible'] and (item['rect'][0] >= preview['rect'][2] - 20) and (item['rect'][2] <= preview['rect'][2] + 2)]
    if len(scrollbars) != 1:
        raise RuntimeError(f'Expected one Window Preview vertical scrollbar, found {len(scrollbars)}')
    scrollbar = scrollbars[0]
    prior_signature: tuple[int, ...] | None = None
    pages = []
    for page_index in range(max_pages):
        _check_resources(process, memory_limit_mb, min_available_memory_mb, resource_samples, f'activate_window_{window_id:04d}_page_{page_index + 1}')
        win32gui.SendMessageTimeout(scrollbar['parent'], WM_VSCROLL, SB_PAGEDOWN if page_index else SB_TOP, scrollbar['handle'], win32con.SMTO_ABORTIFHUNG, 2000)
        win32gui.RedrawWindow(preview['handle'], None, None, win32con.RDW_INVALIDATE | win32con.RDW_ALLCHILDREN | win32con.RDW_UPDATENOW)
        time.sleep(0.55)
        screenshot_path = out_dir / f'{artifact_prefix}.window_preview_{page_index + 1:02d}.png'
        if not _capture_window(preview['handle'], screenshot_path):
            raise RuntimeError(f'Could not capture Window Preview page {page_index + 1}')
        full_ocr = read_image_text(screenshot_path)
        with Image.open(screenshot_path) as image:
            image_size = [image.width, image.height]
            strip_width = max(42, round(image.width * 0.2))
            strip = image.crop((0, 0, strip_width, image.height)).resize((strip_width * 4, image.height * 4), Image.Resampling.LANCZOS)
        id_strip_path = out_dir / f'{artifact_prefix}.window_preview_{page_index + 1:02d}_ids.png'
        strip.save(id_strip_path)
        entries = _parse_window_preview_ocr(full_ocr, read_image_text(id_strip_path))
        signature = tuple((item['window_id'] for item in entries))
        pages.append({'page': page_index + 1, 'window_ids': list(signature), 'screenshot_path': str(screenshot_path), 'id_strip_path': str(id_strip_path)})
        target = next((item for item in entries if item['window_id'] == window_id), None)
        if target is not None:
            is_partial_bottom_row = float(target['center_y']) > image_size[1] - 70.0 and prior_signature != signature and (page_index + 1 < max_pages)
            if not is_partial_bottom_row:
                native_width = preview['rect'][2] - preview['rect'][0]
                native_height = preview['rect'][3] - preview['rect'][1]
                click_x = round(min(80.0, image_size[0] * 0.45) * native_width / image_size[0])
                row_center_y = min(image_size[1] - 5.0, float(target['center_y']) + 30.0)
                click_y = round(row_center_y * native_height / image_size[1])
                _post_client_double_click(preview_content['handle'], click_x, click_y)
                deadline = time.monotonic() + dialog_timeout
                while time.monotonic() < deadline:
                    views = matching_views()
                    if views:
                        view = max(views, key=lambda item: (item['rect'][2] - item['rect'][0]) * (item['rect'][3] - item['rect'][1]))
                        focus_input = _foreground_click_restore_cursor(main_hwnd, view['handle'], view['rect'][0] + 200, view['rect'][1] + 200)
                        time.sleep(0.75)
                        return {'window_id': window_id, 'title': view['title'], 'view': view, 'already_open': False, 'focus_succeeded': True, 'foreground_input': {'pane_activation': pane_input, 'view_activation': focus_input}, 'preview_pages': pages, 'matched_entry': target, 'click_point': [click_x, click_y]}
                    time.sleep(0.2)
                raise TimeoutError(f'Window {window_id:04d} did not open')
        if prior_signature == signature:
            break
        prior_signature = signature
    raise LookupError(f'Window {window_id:04d} was not found within {max_pages} preview pages')

def inspect_easybuilder_command_route(project_path: Path, out_dir: Path, *, object_id: str | None=None, multiline_alignment: str | None=None, font_size: int | None=None, inspect_more: bool=False, property_tab_index: int | None=None, inspect_color_control: bool=False, image_palette_index: int | None=None, image_state: int | None=None, property_edits: list[dict[str, Any]] | None=None, inspect_picture_library: bool=False, picture_selector=None, move_x: int=0, move_y: int=0, window_id: int | None=None, window_max_pages: int=16, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Probe object-list and property-dialog command routing on a disposable copy."""
    _require_windows()
    import psutil
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    if memory_limit_mb < 512:
        raise ValueError('memory_limit_mb must be at least 512')
    if window_id is not None and (not 0 <= window_id <= 1999):
        raise ValueError('window_id must be between 0 and 1999')
    if not 1 <= window_max_pages <= 64:
        raise ValueError('window_max_pages must be between 1 and 64')
    alignment_indexes = {'left': 0, 'center': 1, 'right': 2}
    if multiline_alignment is not None and multiline_alignment not in alignment_indexes:
        raise ValueError('multiline_alignment must be one of: left, center, right')
    if multiline_alignment is not None and object_id is None:
        raise ValueError('object_id is required when changing alignment')
    if font_size is not None and (not 5 <= font_size <= 255):
        raise ValueError('font_size must be between 5 and 255')
    if font_size is not None and object_id is None:
        raise ValueError('object_id is required when changing font size')
    if not -500 <= move_x <= 500 or not -500 <= move_y <= 500:
        raise ValueError('move_x and move_y must be between -500 and 500')
    if property_tab_index is not None and (not 0 <= property_tab_index <= 32):
        raise ValueError('property_tab_index must be between 0 and 32')
    if inspect_color_control and property_tab_index is None:
        raise ValueError('inspect_color_control requires property_tab_index')
    if (inspect_picture_library or picture_selector is not None) and (object_id is None or property_tab_index is None):
        raise ValueError('图库检查需要对象及图片属性页')
    if image_palette_index is not None and (not 0 <= image_palette_index <= 11):
        raise ValueError('image_palette_index must be between 0 and 11')
    if image_state is not None and (not 0 <= image_state <= 255):
        raise ValueError('image_state must be between 0 and 255')
    if image_state is not None and (object_id is None or property_tab_index is None):
        raise ValueError('image_state requires object_id and property_tab_index')
    if image_palette_index is not None and (object_id is None or property_tab_index is None or (not inspect_color_control)):
        raise ValueError('image_palette_index requires object_id, property_tab_index, and inspect_color_control')
    normalized_property_edits = _validate_property_edits(property_edits) if property_edits is not None else None
    if normalized_property_edits is not None and (object_id is None or property_tab_index is None):
        raise ValueError('property_edits requires object_id and property_tab_index')
    if normalized_property_edits is not None and any((value is not None for value in (multiline_alignment, font_size, image_palette_index, image_state))):
        raise ValueError('property_edits cannot be combined with specialized property changes')
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated command inspection. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{_base_project_stem(project_path)}.command_probe_{timestamp}{project_path.suffix.lower()}'
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    result_path = out_dir / f'{project_copy.stem}.command.json'
    before_screenshot = out_dir / f'{project_copy.stem}.before.png'
    selection_screenshot = out_dir / f'{project_copy.stem}.selected.png'
    dialog_screenshot = out_dir / f'{project_copy.stem}.dialog.png'
    property_screenshot = out_dir / f'{project_copy.stem}.property.png'
    property_modified_screenshot = out_dir / f'{project_copy.stem}.property_modified.png'
    more_screenshot = out_dir / f'{project_copy.stem}.more.png'
    property_tab_screenshot = out_dir / f'{project_copy.stem}.property_tab.png'
    property_state_screenshot = out_dir / f'{project_copy.stem}.property_state.png'
    property_state_status_screenshot = out_dir / f'{project_copy.stem}.property_state_status.png'
    color_control_screenshot = out_dir / f'{project_copy.stem}.color_control.png'
    color_popup_screenshot = out_dir / f'{project_copy.stem}.color_popup.png'
    color_popup_selected_screenshot = out_dir / f'{project_copy.stem}.color_popup_selected.png'
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'requested_object_id': object_id, 'requested_window_id': window_id, 'requested_changes': {'multiline_alignment': multiline_alignment, 'font_size': font_size, 'image_palette_index': image_palette_index, 'image_state': image_state, 'property_edits': normalized_property_edits, 'move_x': move_x, 'move_y': move_y}, 'inspect_more': inspect_more, 'property_tab_index': property_tab_index, 'inspect_color_control': inspect_color_control, 'commands': [{'name': 'select_all_objects', 'command_id': SELECT_ALL_OBJECTS_COMMAND_ID}, {'name': 'object_properties', 'command_id': OBJECT_PROPERTIES_COMMAND_ID}], 'resource_samples': [], 'notices': [], 'interaction': 'allowlisted native control and WM_COMMAND routing on a disposable project copy'}
    process = None
    main_hwnd: int | None = None
    dialog_hwnd: int | None = None
    property_dialog_hwnd: int | None = None
    more_dialog_hwnd: int | None = None
    try:
        popen = subprocess.Popen([str(executable_path), str(project_copy)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(popen.pid)
        result['pid'] = process.pid
        main_hwnd = _wait_for_main_window(process, project_copy.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        for _ in range(8):
            startup_dialogs = _close_known_startup_dialogs(process.pid)
            if not startup_dialogs:
                break
            result['notices'].extend(startup_dialogs)
            time.sleep(0.5)
        time.sleep(1.0)
        active_view: dict[str, Any] | None = None
        if window_id is not None:
            result['window_activation'] = _activate_easybuilder_window_by_id(main_hwnd, process, window_id, out_dir, project_copy.stem, max_pages=window_max_pages, dialog_timeout=dialog_timeout, memory_limit_mb=memory_limit_mb, min_available_memory_mb=min_available_memory_mb, resource_samples=result['resource_samples'])
            active_view = result['window_activation'].get('view')
        before_capture = _capture_window(main_hwnd, before_screenshot)
        if before_capture:
            result['before_screenshot_path'] = before_capture
        existing_handles = {item['handle'] for item in _top_level_window_details(process.pid)}
        result['command_route_attempts'] = []
        command_route_attempt_limit = 3
        for attempt in range(command_route_attempt_limit):
            attempt_record: dict[str, Any] = {'attempt': attempt + 1}
            if attempt and active_view is not None:
                attempt_record['foreground_input'] = _foreground_click_restore_cursor(main_hwnd, active_view['handle'], active_view['rect'][0] + 200, active_view['rect'][1] + 200)
                time.sleep(0.5)
            _post_editor_command(main_hwnd, SELECT_ALL_OBJECTS_COMMAND_ID)
            time.sleep(0.5)
            _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], f'select_all_objects_attempt_{attempt + 1}')
            if attempt == 0:
                selected_capture = _capture_window(main_hwnd, selection_screenshot)
                if selected_capture:
                    result['selection_screenshot_path'] = selected_capture
            _post_editor_command(main_hwnd, OBJECT_PROPERTIES_COMMAND_ID)
            deadline = time.monotonic() + dialog_timeout
            while time.monotonic() < deadline:
                _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], f'object_properties_attempt_{attempt + 1}')
                candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing_handles and item['class_name'] == '#32770']
                if candidates:
                    dialog = candidates[0]
                    dialog_hwnd = dialog['handle']
                    controls = _child_window_details(dialog_hwnd)
                    result['dialog'] = dialog
                    result['dialog_controls'] = controls
                    result['dialog_control_summary'] = _summarize_native_controls(controls)
                    listbox = _child_by_control_id(dialog_hwnd, 1343)
                    items = _listbox_items(listbox['handle'])
                    result['object_ids'] = items
                    captured = _capture_window(dialog_hwnd, dialog_screenshot)
                    if captured:
                        result['dialog_screenshot_path'] = captured
                    attempt_record['dialog_opened'] = True
                    break
                time.sleep(0.25)
            attempt_record.setdefault('dialog_opened', False)
            result['command_route_attempts'].append(attempt_record)
            if dialog_hwnd:
                break
        if not dialog_hwnd:
            raise TimeoutError(f'No object property dialog appeared after {command_route_attempt_limit} attempts of {dialog_timeout} seconds')
        if object_id is None:
            result['ok'] = True
        else:
            listbox = _child_by_control_id(dialog_hwnd, 1343)
            selected_index = _select_listbox_item(listbox['handle'], result['object_ids'], object_id)
            result['selected_object'] = {'id': result['object_ids'][selected_index], 'index': selected_index}
            property_button = _child_by_control_id(dialog_hwnd, 3)
            property_existing_handles = {item['handle'] for item in _top_level_window_details(process.pid)}
            _click_native_button(property_button['handle'])
            property_deadline = time.monotonic() + dialog_timeout
            while time.monotonic() < property_deadline:
                _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], 'object_property_dialog')
                property_candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in property_existing_handles and item['class_name'] == '#32770']
                if property_candidates:
                    property_dialog = property_candidates[0]
                    property_dialog_hwnd = property_dialog['handle']
                    property_controls = _child_window_details(property_dialog_hwnd)
                    result['property_dialog'] = property_dialog
                    result['property_dialog_controls'] = property_controls
                    result['property_dialog_control_summary'] = _summarize_native_controls(property_controls)
                    result['property_control_values'] = _standard_control_values(property_controls)
                    captured = _capture_window(property_dialog_hwnd, property_screenshot)
                    if captured:
                        result['property_dialog_screenshot_path'] = captured
                    result['ok'] = True
                    break
                time.sleep(0.25)
            if not property_dialog_hwnd:
                raise TimeoutError(f'No property dialog appeared for object {object_id!r} within {dialog_timeout} seconds')
            if property_tab_index is not None:
                result['property_dialog_uia'] = _inspect_dialog_uia(property_dialog_hwnd, tab_index=property_tab_index, timeout=max(30.0, dialog_timeout * 2), max_controls=512)
                time.sleep(0.5)
                property_tab_controls = _child_window_details(property_dialog_hwnd)
                result['property_tab_native_controls'] = property_tab_controls
                result['property_tab_native_control_values'] = _standard_control_values(property_tab_controls)
                captured = _capture_window(property_dialog_hwnd, property_tab_screenshot)
                active_property_screenshot = property_tab_screenshot
                if captured:
                    result['property_tab_screenshot_path'] = captured
                    result['property_tab_ocr'] = read_image_text(property_tab_screenshot)
                if inspect_picture_library or picture_selector is not None:
                    if __package__:
                        from .editor_ops_picker import inspect_picker
                    else:
                        from editor_ops_picker import inspect_picker
                    result['picture_library'] = inspect_picker(process.pid, property_dialog_hwnd, out_dir, picture_selector)
                if normalized_property_edits is not None:
                    edit_result = _edit_dialog_uia(property_dialog_hwnd, property_tab_index, normalized_property_edits, timeout=max(30.0, dialog_timeout * 2))
                    if edit_result.get('error'):
                        raise RuntimeError(f"Property UIA edit failed: {edit_result['error']}")
                    if len(edit_result.get('edits', [])) != len(normalized_property_edits):
                        raise RuntimeError('Property UIA edit count verification failed')
                    result['property_uia_edit'] = edit_result
                    result['applied_changes'] = {'property_edits': edit_result['edits']}
                    result['property_dialog_uia_after'] = _inspect_dialog_uia(property_dialog_hwnd, tab_index=property_tab_index, timeout=max(30.0, dialog_timeout * 2), max_controls=512)
                    time.sleep(0.5)
                if image_state is not None:
                    from PIL import Image
                    state_control = _child_by_control_id(property_dialog_hwnd, 1208, visible_only=True)
                    before_state = _combobox_state(state_control['handle'])
                    state_matches = [index for index, item in enumerate(before_state['items']) if item.strip() == str(image_state)]
                    if len(state_matches) != 1:
                        raise LookupError(f'Image state {image_state} is not a unique option in the EasyBuilder image-state ComboBox')
                    _select_combobox_index_with_keys(state_control, state_matches[0])
                    time.sleep(0.5)
                    after_state = _combobox_state(state_control['handle'])
                    if after_state['selected_index'] != state_matches[0] or after_state['selected_text'].strip() != str(image_state):
                        raise RuntimeError(f'Image-state ComboBox verification failed for {image_state}')
                    state_capture = _capture_window(property_dialog_hwnd, property_state_screenshot)
                    if not state_capture:
                        raise RuntimeError('Could not capture the selected image state')
                    state_ocr = read_image_text(property_state_screenshot)
                    status_match = _find_ocr_match(result['property_tab_ocr'], '状态', 0)['selected']
                    status_xs = [float(point[0]) for point in status_match['box']]
                    status_ys = [float(point[1]) for point in status_match['box']]
                    with Image.open(property_state_screenshot) as image:
                        crop_box = (max(0, round(max(status_xs) - 4)), max(0, round(min(status_ys) - 15)), min(image.width, round(image.width * 0.95)), min(image.height, round(max(status_ys) + 15)))
                        status_crop = image.crop(crop_box)
                        status_crop = status_crop.resize((status_crop.width * 4, status_crop.height * 4), Image.Resampling.LANCZOS)
                        status_crop.save(property_state_status_screenshot)
                    status_ocr = read_image_text(property_state_status_screenshot)
                    state_value = _find_image_state_crop_value(status_ocr, image_state)
                    result['selected_image_state'] = {'requested': image_state, 'control_id': state_control['control_id'], 'before': before_state, 'after': after_state, 'status_value': state_value, 'status_crop_box': list(crop_box), 'verification': 'native ComboBox state plus enlarged OCR status value'}
                    result['property_state_screenshot_path'] = state_capture
                    result['property_state_status_screenshot_path'] = str(property_state_status_screenshot)
                    result['property_state_status_ocr'] = status_ocr
                    result['property_state_ocr'] = state_ocr
                    active_property_screenshot = property_state_screenshot
                    result['property_tab_ocr'] = state_ocr
                if inspect_color_control:
                    from PIL import Image
                    color_match = _find_ocr_match(result['property_tab_ocr'], '颜色', 0)
                    center_x, center_y = color_match['selected']['center']
                    dialog_rect = _window_rect(property_dialog_hwnd)
                    with Image.open(active_property_screenshot) as image:
                        image_width, image_height = image.size
                        palette_sample_x = round(center_x + 140)
                        palette_sample_y = round(center_y)
                        result['palette_color_before_rgb'] = list(image.convert('RGB').getpixel((palette_sample_x, palette_sample_y)))
                    dialog_width = dialog_rect[2] - dialog_rect[0]
                    dialog_height = dialog_rect[3] - dialog_rect[1]
                    scale_x = image_width / dialog_width
                    scale_y = image_height / dialog_height
                    screen_x = round(dialog_rect[0] + (center_x + 140) / scale_x)
                    screen_y = round(dialog_rect[1] + center_y / scale_y)
                    existing_color_handles = {item['handle'] for item in _top_level_window_details(process.pid)}
                    result['color_control_input'] = _foreground_click_restore_cursor(main_hwnd, property_dialog_hwnd, screen_x, screen_y)
                    time.sleep(0.75)
                    result['color_control_windows'] = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing_color_handles]
                    color_popups = [item for item in result['color_control_windows'] if item['class_name'] == 'Qt5QWindowPopupDropShadowSaveBits']
                    if color_popups:
                        captured = _capture_window(color_popups[0]['handle'], color_popup_screenshot)
                        if captured:
                            result['color_popup_screenshot_path'] = captured
                            result['color_popup_ocr'] = read_image_text(color_popup_screenshot)
                        if image_palette_index is not None:
                            if not captured:
                                raise RuntimeError('Could not capture the color palette popup')
                            popup_hwnd = color_popups[0]['handle']
                            popup_rect = _window_rect(popup_hwnd)
                            with Image.open(color_popup_screenshot) as image:
                                popup_image_width, popup_image_height = image.size
                            popup_width = popup_rect[2] - popup_rect[0]
                            popup_height = popup_rect[3] - popup_rect[1]
                            popup_scale_x = popup_image_width / popup_width
                            popup_scale_y = popup_image_height / popup_height
                            palette_image_x, palette_image_y = _palette_swatch_image_point(popup_image_width, popup_image_height, image_palette_index)
                            palette_screen_x = round(popup_rect[0] + palette_image_x / popup_scale_x)
                            palette_screen_y = round(popup_rect[1] + palette_image_y / popup_scale_y)
                            result['palette_coordinate_mapping'] = {'popup_rect': popup_rect, 'popup_image_size': [popup_image_width, popup_image_height], 'scale': [popup_scale_x, popup_scale_y], 'grid': {'columns': 6, 'rows': 2}, 'palette_image_point': [palette_image_x, palette_image_y], 'palette_screen_point': [palette_screen_x, palette_screen_y]}
                            palette_client_x = round(palette_image_x / popup_scale_x)
                            palette_client_y = round(palette_image_y / popup_scale_y)
                            _post_client_click(popup_hwnd, palette_client_x, palette_client_y)
                            result['palette_input'] = {'method': 'native_client_click', 'client_point': [palette_client_x, palette_client_y]}
                            time.sleep(0.3)
                            if _user32().IsWindow(popup_hwnd) and _user32().IsWindowVisible(popup_hwnd):
                                result['palette_input']['foreground_fallback'] = _foreground_click_restore_cursor(property_dialog_hwnd, popup_hwnd, palette_screen_x, palette_screen_y)
                                time.sleep(0.3)
                            if _user32().IsWindow(popup_hwnd) and _user32().IsWindowVisible(popup_hwnd):
                                captured = _capture_window(popup_hwnd, color_popup_selected_screenshot)
                                if captured:
                                    result['color_popup_selected_screenshot_path'] = captured
                                _post_key(popup_hwnd, VK_ESCAPE)
                            popup_close_deadline = time.monotonic() + dialog_timeout
                            while _user32().IsWindow(popup_hwnd) and _user32().IsWindowVisible(popup_hwnd) and (time.monotonic() < popup_close_deadline):
                                time.sleep(0.1)
                            if _user32().IsWindow(popup_hwnd) and _user32().IsWindowVisible(popup_hwnd):
                                _user32().PostMessageW(popup_hwnd, WM_CLOSE, 0, 0)
                                time.sleep(0.3)
                            if _user32().IsWindow(popup_hwnd) and _user32().IsWindowVisible(popup_hwnd):
                                raise TimeoutError('Color palette popup did not close after selection')
                            result['applied_changes'] = {'image_palette_index': image_palette_index}
                            time.sleep(0.5)
                    elif image_palette_index is not None:
                        raise RuntimeError('Color palette popup did not appear')
                    captured = _capture_window(property_dialog_hwnd, color_control_screenshot)
                    if captured:
                        result['color_control_screenshot_path'] = captured
                        result['color_control_ocr'] = read_image_text(color_control_screenshot)
                        if image_palette_index is not None:
                            with Image.open(color_control_screenshot) as image:
                                result['palette_color_after_rgb'] = list(image.convert('RGB').getpixel((palette_sample_x, palette_sample_y)))
                            if result['palette_color_after_rgb'] == result['palette_color_before_rgb']:
                                raise RuntimeError('Palette selection did not change the image tint control')
            if inspect_more:
                more_button = _child_by_control_id(property_dialog_hwnd, 1607, visible_only=True)
                more_existing_handles = {item['handle'] for item in _top_level_window_details(process.pid)}
                _click_native_button(more_button['handle'])
                time.sleep(1.0)
                more_candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in more_existing_handles and item['class_name'] == '#32770']
                if more_candidates:
                    more_dialog = more_candidates[0]
                    more_dialog_hwnd = more_dialog['handle']
                    more_controls = _child_window_details(more_dialog_hwnd)
                    result['more_dialog'] = more_dialog
                    result['more_dialog_controls'] = more_controls
                    result['more_dialog_control_summary'] = _summarize_native_controls(more_controls)
                    result['more_control_values'] = _standard_control_values(more_controls)
                    captured = _capture_window(more_dialog_hwnd, more_screenshot)
                else:
                    expanded_controls = _child_window_details(property_dialog_hwnd)
                    result['expanded_property_dialog_controls'] = expanded_controls
                    result['expanded_property_control_values'] = _standard_control_values(expanded_controls)
                    captured = _capture_window(property_dialog_hwnd, more_screenshot)
                if captured:
                    result['more_screenshot_path'] = captured
            if multiline_alignment is not None or font_size is not None or image_palette_index is not None or (normalized_property_edits is not None) or (result.get('picture_library', {}).get('applied') is True):
                applied_changes: dict[str, Any] = dict(result.get('applied_changes', {}))
                if font_size is not None:
                    size_control = _child_by_control_id(property_dialog_hwnd, 1439, visible_only=True)
                    before_size = _combobox_state(size_control['handle'])
                    size_matches = [index for index, item in enumerate(before_size['items']) if item.strip() == str(font_size)]
                    if len(size_matches) != 1:
                        raise LookupError(f'Font size {font_size} is not a unique option in the EasyBuilder dialog')
                    _set_combobox_index(size_control, size_matches[0])
                    after_size = _combobox_state(size_control['handle'])
                    if after_size['selected_index'] != size_matches[0]:
                        raise RuntimeError('Font size verification failed')
                    applied_changes['font_size'] = {'before': before_size['selected_text'], 'after': after_size['selected_text'], 'requested': font_size}
                if multiline_alignment is not None:
                    alignment_control = _child_by_control_id(property_dialog_hwnd, 1051, visible_only=True)
                    before_alignment = _combobox_state(alignment_control['handle'])
                    target_index = alignment_indexes[multiline_alignment]
                    _set_combobox_index(alignment_control, target_index)
                    after_alignment = _combobox_state(alignment_control['handle'])
                    if after_alignment['selected_index'] != target_index:
                        raise RuntimeError(f"Alignment verification failed: expected index {target_index}, got {after_alignment['selected_index']}")
                    applied_changes['multiline_alignment'] = {'before_index': before_alignment['selected_index'], 'after_index': after_alignment['selected_index'], 'requested': multiline_alignment}
                time.sleep(0.5)
                result['applied_changes'] = applied_changes
                captured = _capture_window(property_dialog_hwnd, property_modified_screenshot)
                if captured:
                    result['property_modified_screenshot_path'] = captured
                ok_button = _child_by_control_id(property_dialog_hwnd, 1, visible_only=True)
                _click_native_button(ok_button['handle'])
                close_deadline = time.monotonic() + dialog_timeout
                while _user32().IsWindow(property_dialog_hwnd) and time.monotonic() < close_deadline:
                    time.sleep(0.1)
                if _user32().IsWindow(property_dialog_hwnd):
                    raise TimeoutError('Object property dialog did not close after OK')
                close_button = _child_by_control_id(dialog_hwnd, 2, visible_only=True)
                _click_native_button(close_button['handle'])
                selection_close_deadline = time.monotonic() + dialog_timeout
                while _user32().IsWindow(dialog_hwnd) and time.monotonic() < selection_close_deadline:
                    time.sleep(0.1)
                if _user32().IsWindow(dialog_hwnd):
                    raise TimeoutError('Object selection dialog did not close')
                movement_commands = [MOVE_OBJECT_RIGHT_COMMAND_ID if move_x > 0 else MOVE_OBJECT_LEFT_COMMAND_ID] * abs(move_x)
                movement_commands.extend([MOVE_OBJECT_DOWN_COMMAND_ID if move_y > 0 else MOVE_OBJECT_UP_COMMAND_ID] * abs(move_y))
                for index, command_id in enumerate(movement_commands, start=1):
                    _post_editor_command(main_hwnd, command_id)
                    if index % 25 == 0:
                        time.sleep(0.05)
                if movement_commands:
                    time.sleep(0.5)
                    applied_changes['move'] = {'x': move_x, 'y': move_y, 'command_count': len(movement_commands), 'verification': 'deferred to compiled simulator screenshot'}
                _post_editor_command(main_hwnd, SAVE_PROJECT_COMMAND_ID)
                save_deadline = time.monotonic() + dialog_timeout
                while time.monotonic() < save_deadline:
                    try:
                        current_hash = _sha256(project_copy)
                    except PermissionError:
                        time.sleep(0.25)
                        continue
                    if current_hash != copy_hash_before:
                        result['saved_copy_sha256'] = current_hash
                        result['saved'] = True
                        break
                    time.sleep(0.25)
                if not result.get('saved'):
                    raise TimeoutError('Project copy hash did not change after save command')
                result['commands'].append({'name': 'save_project_copy', 'command_id': SAVE_PROJECT_COMMAND_ID})
                result['ok'] = True
    except Exception as exc:
        result['ok'] = False
        result['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        if more_dialog_hwnd:
            _user32().PostMessageW(more_dialog_hwnd, WM_CLOSE, 0, 0)
            time.sleep(0.3)
        if property_dialog_hwnd:
            _user32().PostMessageW(property_dialog_hwnd, WM_CLOSE, 0, 0)
            time.sleep(0.3)
        if dialog_hwnd:
            _user32().PostMessageW(dialog_hwnd, WM_CLOSE, 0, 0)
            time.sleep(0.3)
        result['forced_cleanup'] = _close_owned_process(process, main_hwnd) if process is not None else False
        result['source_sha256_after'] = _sha256(project_path)
        result['copy_sha256_after'] = _sha256(project_copy)
        result['source_unchanged'] = result['source_sha256_after'] == source_hash_before
        result['copy_unchanged'] = result['copy_sha256_after'] == copy_hash_before
        result['result_path'] = str(result_path)
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result

def inspect_easybuilder_object_properties(project_path: Path, out_dir: Path, object_id: str, *, window_id: int | None=None, window_max_pages: int=16, property_tab_index: int | None=None, image_state: int | None=None, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Inspect an exact EasyBuilder object ID and optionally activate one property tab."""
    result = inspect_easybuilder_command_route(project_path, out_dir, object_id=object_id, window_id=window_id, window_max_pages=window_max_pages, property_tab_index=property_tab_index, image_state=image_state, executable_path=executable_path, load_timeout=load_timeout, dialog_timeout=dialog_timeout, memory_limit_mb=memory_limit_mb, min_available_memory_mb=min_available_memory_mb)
    values = json.loads(json.dumps(result.get('property_control_values', {})))
    for value in values.values():
        items = value.pop('items', None)
        if items is not None:
            value['item_count'] = len(items)
    keys = ('ok', 'source_project', 'project_copy', 'requested_object_id', 'requested_window_id', 'window_activation', 'object_ids', 'selected_object', 'property_dialog', 'property_dialog_screenshot_path', 'property_tab_index', 'property_dialog_uia', 'property_tab_screenshot_path', 'selected_image_state', 'property_state_screenshot_path', 'property_state_status_screenshot_path', 'forced_cleanup', 'source_sha256_before', 'source_sha256_after', 'source_unchanged', 'copy_sha256_before', 'copy_sha256_after', 'copy_unchanged', 'result_path', 'error')
    compact = {key: result[key] for key in keys if key in result}
    compact['property_control_values'] = values
    summary = result.get('property_dialog_control_summary', {})
    compact['property_dialog_control_summary'] = {key: summary[key] for key in ('count', 'visible_count', 'enabled_count', 'class_counts') if key in summary}
    ocr = result.get('property_tab_ocr')
    if ocr is not None:
        compact['property_tab_ocr'] = {key: ocr[key] for key in ('texts', 'scores', 'error') if key in ocr}
    samples = result.get('resource_samples', [])
    if samples:
        compact['resource_summary'] = {'sample_count': len(samples), 'peak_working_set_mb': max((item['working_set_mb'] for item in samples)), 'peak_private_mb': max((item['private_mb'] for item in samples)), 'minimum_available_system_mb': min((item['available_system_mb'] for item in samples))}
    return compact

def list_easybuilder_screen_objects(project_path: Path, out_dir: Path, *, window_id: int | None=None, window_max_pages: int=16, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """List exact object IDs visible on the active EasyBuilder screen."""
    result = inspect_easybuilder_command_route(project_path, out_dir, window_id=window_id, window_max_pages=window_max_pages, executable_path=executable_path, load_timeout=load_timeout, dialog_timeout=dialog_timeout, memory_limit_mb=memory_limit_mb, min_available_memory_mb=min_available_memory_mb)
    object_ids = [str(item) for item in result.get('object_ids', [])]
    type_counts: dict[str, int] = {}
    for object_id in object_ids:
        prefix = object_id.split('_', 1)[0]
        type_counts[prefix] = type_counts.get(prefix, 0) + 1
    keys = ('ok', 'source_project', 'project_copy', 'requested_window_id', 'window_activation', 'before_screenshot_path', 'selection_screenshot_path', 'dialog_screenshot_path', 'forced_cleanup', 'source_sha256_before', 'source_sha256_after', 'source_unchanged', 'copy_sha256_before', 'copy_sha256_after', 'copy_unchanged', 'result_path', 'error')
    compact = {key: result[key] for key in keys if key in result}
    compact.update({'object_ids': object_ids, 'object_count': len(object_ids), 'type_counts': type_counts})
    return compact

def audit_easybuilder_windows(project_path: Path, out_dir: Path, *, window_ids: list[int] | None=None, include_objects: bool=True, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=5.0, max_pages: int=32, max_windows: int=64, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Capture and inspect selected or all EasyBuilder windows on a disposable copy."""
    _require_windows()
    import psutil
    from PIL import Image
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    if not 1 <= max_pages <= 64:
        raise ValueError('max_pages must be between 1 and 64')
    if not 1 <= max_windows <= 128:
        raise ValueError('max_windows must be between 1 and 128')
    if not 1.0 <= dialog_timeout <= 60.0:
        raise ValueError('dialog_timeout must be between 1 and 60 seconds')
    if memory_limit_mb < 512:
        raise ValueError('memory_limit_mb must be at least 512')
    requested_ids = None
    if window_ids is not None:
        requested_ids = []
        for value in window_ids:
            window_id = int(value)
            if not 0 <= window_id <= 1999:
                raise ValueError('window_ids must contain values between 0 and 1999')
            if window_id not in requested_ids:
                requested_ids.append(window_id)
        if not requested_ids:
            raise ValueError('window_ids must not be empty when provided')
        if len(requested_ids) > max_windows:
            raise ValueError('window_ids exceeds max_windows')
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated window audit. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{project_path.stem}.window_audit_{timestamp}{project_path.suffix.lower()}'
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    result_path = out_dir / f'{project_copy.stem}.audit.json'
    report_path = out_dir / f'{project_copy.stem}.audit.md'
    target_set = set(requested_ids) if requested_ids is not None else None
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'requested_window_ids': requested_ids, 'include_objects': include_objects, 'max_pages': max_pages, 'max_windows': max_windows, 'pages': [], 'windows': [], 'resource_samples': [], 'notices': [], 'foreground_inputs': [], 'interaction': 'one cursor-restored pane-tab click when needed, native preview paging and row activation, bounded local OCR and native object-list inspection, no project save'}
    process = None
    main_hwnd: int | None = None
    seen_ids: set[int] = set()
    try:
        popen = subprocess.Popen([str(executable_path), str(project_copy)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(popen.pid)
        result['pid'] = process.pid
        main_hwnd = _wait_for_main_window(process, project_copy.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        for _ in range(8):
            startup_dialogs = _close_known_startup_dialogs(process.pid)
            if not startup_dialogs:
                break
            result['notices'].extend(startup_dialogs)
            time.sleep(0.5)
        time.sleep(1.0)
        controls = _child_window_details(main_hwnd)
        panes = [item for item in controls if item['control_id'] in {2282, 2287, 2288}]
        active_panes = [item for item in panes if item['visible']]
        if len(active_panes) != 1:
            raise RuntimeError(f'Expected one active left pane, found {len(active_panes)}')
        if active_panes[0]['control_id'] != 2288:
            pane = active_panes[0]
            result['foreground_inputs'].append(_foreground_click_restore_cursor(main_hwnd, main_hwnd, pane['rect'][0] + 125, pane['rect'][3] + 12))
            time.sleep(1.0)
        controls = _child_window_details(main_hwnd)
        preview_matches = [item for item in controls if item['control_id'] == 2288 and item['visible']]
        if len(preview_matches) != 1:
            raise RuntimeError(f'Expected one visible Window Preview pane, found {len(preview_matches)}')
        preview = preview_matches[0]
        content_matches = [item for item in controls if item['control_id'] == 1 and item['class_name'] == 'AfxWnd140u' and item['visible'] and (item['rect'][0] >= preview['rect'][0]) and (item['rect'][1] >= preview['rect'][1]) and (item['rect'][2] <= preview['rect'][2]) and (item['rect'][3] <= preview['rect'][3])]
        if not content_matches:
            raise RuntimeError('Could not locate the native Window Preview content control')
        preview_content = max(content_matches, key=lambda item: (item['rect'][2] - item['rect'][0]) * (item['rect'][3] - item['rect'][1]))
        scrollbars = [item for item in controls if item['class_name'] == 'ScrollBar' and item['control_id'] == 6 and item['visible'] and (item['rect'][0] >= preview['rect'][2] - 20) and (item['rect'][2] <= preview['rect'][2] + 2)]
        if len(scrollbars) != 1:
            raise RuntimeError(f'Expected one Window Preview vertical scrollbar, found {len(scrollbars)}')
        scrollbar = scrollbars[0]
        result['preview_pane'] = preview
        result['preview_content'] = preview_content
        result['scrollbar'] = scrollbar
        _user32().PostMessageW(scrollbar['parent'], WM_VSCROLL, SB_TOP, scrollbar['handle'])
        time.sleep(0.5)
        prior_signature: tuple[int, ...] | None = None
        for page_index in range(max_pages):
            if len(result['windows']) >= max_windows:
                result['stopped_reason'] = 'max_windows_reached'
                break
            _user32().PostMessageW(scrollbar['parent'], WM_VSCROLL, SB_TOP, scrollbar['handle'])
            time.sleep(0.5)
            for _ in range(page_index):
                _user32().PostMessageW(scrollbar['parent'], WM_VSCROLL, SB_PAGEDOWN, scrollbar['handle'])
                time.sleep(0.5)
            _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], f'window_audit_page_{page_index + 1}')
            preview_path = out_dir / f'{project_copy.stem}.preview_{page_index + 1:02d}.png'
            if not _capture_window(preview['handle'], preview_path):
                raise RuntimeError(f'Could not capture Window Preview page {page_index + 1}')
            full_ocr = read_image_text(preview_path)
            with Image.open(preview_path) as image:
                image_size = [image.width, image.height]
                strip_width = max(42, round(image.width * 0.2))
                strip = image.crop((0, 0, strip_width, image.height)).resize((strip_width * 4, image.height * 4), Image.Resampling.LANCZOS)
            id_strip_path = out_dir / f'{project_copy.stem}.preview_{page_index + 1:02d}_ids.png'
            strip.save(id_strip_path)
            entries = _parse_window_preview_ocr(full_ocr, read_image_text(id_strip_path))
            signature = tuple((item['window_id'] for item in entries))
            result['pages'].append({'page': page_index + 1, 'window_ids': list(signature), 'screenshot_path': str(preview_path), 'id_strip_path': str(id_strip_path)})
            for entry in entries:
                window_id = int(entry['window_id'])
                if window_id in seen_ids or (target_set is not None and window_id not in target_set):
                    continue
                if float(entry['center_y']) > image_size[1] - 70.0 and prior_signature != signature and (page_index + 1 < max_pages):
                    continue
                if len(result['windows']) >= max_windows:
                    break
                seen_ids.add(window_id)
                record: dict[str, Any] = {'window_id': window_id, 'display_id': f'{window_id:04d}', 'labels': entry.get('labels', []), 'preview_page': page_index + 1, 'object_ids': [], 'type_counts': {}}
                try:
                    current_controls = _child_window_details(main_hwnd)
                    current_previews = [item for item in current_controls if item['control_id'] == 2288 and item['visible']]
                    if len(current_previews) != 1:
                        raise RuntimeError('Window Preview pane became unavailable')
                    current_preview = current_previews[0]
                    current_contents = [item for item in current_controls if item['control_id'] == 1 and item['class_name'] == 'AfxWnd140u' and item['visible'] and (item['rect'][0] >= current_preview['rect'][0]) and (item['rect'][1] >= current_preview['rect'][1]) and (item['rect'][2] <= current_preview['rect'][2]) and (item['rect'][3] <= current_preview['rect'][3])]
                    if not current_contents:
                        raise RuntimeError('Window Preview content became unavailable')
                    current_content = max(current_contents, key=lambda item: (item['rect'][2] - item['rect'][0]) * (item['rect'][3] - item['rect'][1]))
                    native_width = current_preview['rect'][2] - current_preview['rect'][0]
                    native_height = current_preview['rect'][3] - current_preview['rect'][1]
                    click_x = round(min(80.0, image_size[0] * 0.45) * native_width / image_size[0])
                    row_center_y = min(image_size[1] - 5.0, float(entry['center_y']) + 30.0)
                    click_y = round(row_center_y * native_height / image_size[1])
                    _post_client_double_click(current_content['handle'], click_x, click_y)
                    deadline = time.monotonic() + dialog_timeout
                    view = None
                    while time.monotonic() < deadline:
                        views = [item for item in _child_window_details(main_hwnd) if item['class_name'] == 'AfxFrameOrView140u' and item['visible'] and re.match(f'^{window_id}\\s+-\\s+', item['title'])]
                        if views:
                            view = max(views, key=lambda item: (item['rect'][2] - item['rect'][0]) * (item['rect'][3] - item['rect'][1]))
                            break
                        time.sleep(0.2)
                    if view is None:
                        raise TimeoutError(f'Window {window_id:04d} did not open')
                    record['title'] = view['title']
                    record['view_rect'] = view['rect']
                    record['activation'] = 'window_preview_double_click'
                    time.sleep(0.75)
                    screenshot_path = out_dir / f'{project_copy.stem}.window_{window_id:04d}.png'
                    captured = _capture_window(view['handle'], screenshot_path)
                    if not captured:
                        raise RuntimeError(f'Could not capture window {window_id:04d}')
                    record['screenshot_path'] = captured
                    window_ocr = read_image_text(screenshot_path)
                    record['ocr'] = {key: window_ocr[key] for key in ('texts', 'scores', 'boxes', 'error') if key in window_ocr}
                    if include_objects:
                        existing_handles = {item['handle'] for item in _top_level_window_details(process.pid)}
                        dialog = None
                        for attempt in range(2):
                            _post_editor_command(main_hwnd, SELECT_ALL_OBJECTS_COMMAND_ID)
                            time.sleep(0.35)
                            _post_editor_command(main_hwnd, OBJECT_PROPERTIES_COMMAND_ID)
                            dialog_deadline = time.monotonic() + dialog_timeout
                            while time.monotonic() < dialog_deadline:
                                candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing_handles and item['class_name'] == '#32770']
                                if candidates:
                                    dialog = candidates[0]
                                    break
                                time.sleep(0.2)
                            if dialog is not None:
                                break
                            if attempt == 0:
                                result['foreground_inputs'].append(_foreground_click_restore_cursor(main_hwnd, view['handle'], view['rect'][0] + 20, view['rect'][1] + 20))
                                time.sleep(0.5)
                        if dialog is None:
                            record['object_inventory_status'] = 'no_property_dialog'
                        else:
                            dialog_controls = _child_window_details(dialog['handle'])
                            listboxes = [item for item in dialog_controls if item['control_id'] == 1343]
                            if len(listboxes) == 1:
                                object_ids = [str(item) for item in _listbox_items(listboxes[0]['handle'])]
                                record['object_ids'] = object_ids
                                type_counts: dict[str, int] = {}
                                for object_id in object_ids:
                                    prefix = object_id.split('_', 1)[0]
                                    type_counts[prefix] = type_counts.get(prefix, 0) + 1
                                record['type_counts'] = type_counts
                                record['object_inventory_status'] = 'exact_object_list'
                            else:
                                record['object_inventory_status'] = 'direct_property_dialog'
                                record['object_count_estimate'] = 1
                            _user32().PostMessageW(dialog['handle'], WM_CLOSE, 0, 0)
                            time.sleep(0.25)
                    record['object_count'] = len(record['object_ids'])
                    record['ok'] = True
                except Exception as exc:
                    record['ok'] = False
                    record['error'] = f'{type(exc).__name__}: {exc}'
                result['windows'].append(record)
            if target_set is not None and target_set.issubset(seen_ids):
                result['stopped_reason'] = 'requested_windows_found'
                break
            if prior_signature == signature:
                result['stopped_reason'] = 'preview_page_repeated'
                break
            prior_signature = signature
        else:
            result['stopped_reason'] = 'max_pages_reached'
        result['audited_window_count'] = len(result['windows'])
        result['successful_window_count'] = sum((bool(item.get('ok')) for item in result['windows']))
        result['object_total'] = sum((int(item.get('object_count', 0)) for item in result['windows']))
        result['missing_window_ids'] = sorted(target_set - seen_ids) if target_set is not None else []
        result['ok'] = bool(result['windows']) and (not result['missing_window_ids']) and all((bool(item.get('ok')) for item in result['windows']))
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        result['forced_cleanup'] = _close_owned_process(process, main_hwnd) if process is not None else False
        result['source_sha256_after'] = _sha256(project_path)
        result['copy_sha256_after'] = _sha256(project_copy)
        result['source_unchanged'] = result['source_sha256_after'] == source_hash_before
        result['copy_unchanged'] = result['copy_sha256_after'] == copy_hash_before
        result['result_path'] = str(result_path)
        result['report_path'] = str(report_path)
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        lines = ['# EasyBuilder Window Audit', '', f"- OK: `{result.get('ok', False)}`", f"- Audited windows: `{result.get('audited_window_count', len(result.get('windows', [])))}`", f"- Exact object IDs: `{result.get('object_total', 0)}`", f"- Source unchanged: `{result.get('source_unchanged', False)}`", '', '| Window | Title | Objects | Inventory | Screenshot |', '|---:|---|---:|---|---|']
        lines.extend(('| {display_id} | {title} | {count} | {status} | {screenshot} |'.format(display_id=item.get('display_id', ''), title=str(item.get('title', '')).replace('|', '\\|'), count=item.get('object_count', 0), status=item.get('object_inventory_status', 'disabled'), screenshot=item.get('screenshot_path', '')) for item in result.get('windows', [])))
        report_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    compact_windows = []
    for item in result.get('windows', []):
        compact_windows.append({key: item[key] for key in ('window_id', 'display_id', 'title', 'labels', 'ok', 'object_count', 'type_counts', 'object_inventory_status', 'screenshot_path', 'error') if key in item})
    compact_keys = ('ok', 'source_project', 'project_copy', 'requested_window_ids', 'audited_window_count', 'successful_window_count', 'object_total', 'missing_window_ids', 'stopped_reason', 'source_unchanged', 'copy_unchanged', 'forced_cleanup', 'result_path', 'report_path', 'error')
    compact = {key: result[key] for key in compact_keys if key in result}
    compact['windows'] = compact_windows
    return compact

def modify_easybuilder_image_palette(project_path: Path, out_dir: Path, object_id: str, palette_index: int, *, window_id: int | None=None, window_max_pages: int=16, image_state: int | None=None, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Apply one fixed image-tint color to an exact object and optional state."""
    if not 0 <= palette_index <= 11:
        raise ValueError('palette_index must be between 0 and 11')
    if image_state is not None and (not 0 <= image_state <= 255):
        raise ValueError('image_state must be between 0 and 255')
    result = inspect_easybuilder_command_route(project_path, out_dir, object_id=object_id, window_id=window_id, window_max_pages=window_max_pages, property_tab_index=2, inspect_color_control=True, image_palette_index=palette_index, image_state=image_state, executable_path=executable_path, load_timeout=load_timeout, dialog_timeout=dialog_timeout, memory_limit_mb=memory_limit_mb, min_available_memory_mb=min_available_memory_mb)
    keys = ('ok', 'source_project', 'project_copy', 'requested_object_id', 'requested_window_id', 'window_activation', 'selected_object', 'requested_changes', 'applied_changes', 'selected_image_state', 'property_state_screenshot_path', 'property_state_status_screenshot_path', 'palette_color_before_rgb', 'palette_color_after_rgb', 'palette_coordinate_mapping', 'property_modified_screenshot_path', 'saved', 'saved_copy_sha256', 'source_sha256_before', 'source_sha256_after', 'source_unchanged', 'copy_sha256_before', 'copy_sha256_after', 'copy_unchanged', 'forced_cleanup', 'result_path', 'error')
    return {key: result[key] for key in keys if key in result}


def export_easybuilder_macros(project_path: Path, out_dir: Path, *, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=20.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Export every compiled project macro as an EasyBuilder .ebm file."""
    _require_windows()
    import psutil
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated macro export. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{_base_project_stem(project_path)}.macro_export_{timestamp}{project_path.suffix.lower()}'
    export_dir = out_dir / f'macros_{timestamp}'
    export_dir.mkdir(parents=True, exist_ok=False)
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    manifest_path = out_dir / f'{project_copy.stem}.macros.json'
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'export_dir': str(export_dir), 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'compiled_macros': [], 'uncompiled_macros': [], 'exported_files': [], 'resource_samples': [], 'notices': [], 'interaction': 'allowlisted native macro export on a disposable project copy'}
    process = None
    main_hwnd: int | None = None
    error: str | None = None

    def wait_for_new_window(existing: set[int], phase: str) -> dict[str, Any]:
        deadline = time.monotonic() + dialog_timeout
        while time.monotonic() < deadline:
            _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], phase)
            candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing and item['class_name'] == '#32770']
            if candidates:
                return candidates[0]
            time.sleep(0.2)
        raise TimeoutError(f'No {phase} dialog appeared within {dialog_timeout} seconds')
    try:
        popen = subprocess.Popen([str(executable_path), str(project_copy)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(popen.pid)
        result['pid'] = process.pid
        main_hwnd = _wait_for_main_window(process, project_copy.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        time.sleep(1.0)
        existing = {item['handle'] for item in _top_level_window_details(process.pid)}
        _post_editor_command(main_hwnd, MACRO_EDITOR_COMMAND_ID)
        macro_dialog = wait_for_new_window(existing, 'macro_editor')
        macro_hwnd = int(macro_dialog['handle'])
        result['macro_dialog'] = macro_dialog
        result['compiled_macros'] = _listbox_items(_child_by_control_id(macro_hwnd, 1014)['handle'])
        result['uncompiled_macros'] = _listbox_items(_child_by_control_id(macro_hwnd, 1015)['handle'])
        if not result['compiled_macros']:
            result['ok'] = True
        else:
            existing = {item['handle'] for item in _top_level_window_details(process.pid)}
            _click_native_button(_child_by_control_id(macro_hwnd, 1146)['handle'])
            selection_dialog = wait_for_new_window(existing, 'macro_export_selection')
            selection_hwnd = int(selection_dialog['handle'])
            result['selection_dialog'] = selection_dialog
            selection_capture = _capture_window(selection_hwnd, out_dir / f'{project_copy.stem}.macro_selection.png')
            if selection_capture:
                result['selection_screenshot_path'] = selection_capture
            existing = {item['handle'] for item in _top_level_window_details(process.pid)}
            _click_native_button(_child_by_control_id(selection_hwnd, 1)['handle'])
            folder_dialog = wait_for_new_window(existing, 'macro_export_folder')
            folder_hwnd = int(folder_dialog['handle'])
            result['folder_dialog'] = folder_dialog
            _set_native_text(_child_by_control_id(folder_hwnd, 14148)['handle'], str(export_dir))
            _click_native_button(_child_by_control_id(folder_hwnd, 1)['handle'])
            deadline = time.monotonic() + dialog_timeout
            exported: list[Path] = []
            while time.monotonic() < deadline:
                exported = sorted(export_dir.glob('*.ebm'), key=lambda item: item.name.lower())
                if len(exported) >= len(result['compiled_macros']):
                    break
                time.sleep(0.25)
            result['exported_files'] = [{'name': item.name, 'path': str(item), 'size': item.stat().st_size, 'sha256': _sha256(item)} for item in exported]
            if len(exported) != len(result['compiled_macros']):
                raise RuntimeError(f"Macro export count verification failed: expected {len(result['compiled_macros'])}, found {len(exported)}")
            if any((item.stat().st_size <= 0 for item in exported)):
                raise RuntimeError('Macro export produced an empty .ebm file')
            for window in _top_level_window_details(process.pid):
                if window['class_name'] == '#32770' and window['handle'] != macro_hwnd:
                    try:
                        _click_native_button(_child_by_control_id(window['handle'], 1)['handle'])
                    except LookupError:
                        _user32().PostMessageW(window['handle'], WM_CLOSE, 0, 0)
            time.sleep(0.5)
            _click_native_button(_child_by_control_id(macro_hwnd, 2)['handle'])
            time.sleep(0.5)
            result['ok'] = True
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        result['source_sha256_after'] = _sha256(project_path)
        result['source_unchanged'] = result['source_sha256_before'] == result['source_sha256_after']
        result['copy_sha256_after'] = _sha256(project_copy) if project_copy.exists() else None
        result['copy_unchanged'] = result['copy_sha256_before'] == result['copy_sha256_after']
        result['ok'] = bool(result['ok'] and result['source_unchanged'] and result['copy_unchanged'])
        if error:
            result['error'] = error
        if process is not None:
            result['forced_cleanup'] = _close_owned_process(process, main_hwnd)
        result['finished_at'] = datetime.now().isoformat(timespec='seconds')
        result['manifest_path'] = str(manifest_path)
        manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result

def replace_easybuilder_macro_source(project_path: Path, out_dir: Path, macro_name: str, old_text: str, new_text: str, *, expected_match_count: int=1, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=20.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Replace exact macro source text, compile it, and verify the saved source."""
    _require_windows()
    import psutil
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    macro_name = str(macro_name).strip()
    old_text = str(old_text)
    new_text = str(new_text)
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not macro_name:
        raise ValueError('macro_name must contain text')
    if not old_text:
        raise ValueError('old_text must contain text')
    if old_text == new_text:
        raise ValueError('old_text and new_text must differ')
    if not isinstance(expected_match_count, int) or expected_match_count < 1:
        raise ValueError('expected_match_count must be a positive integer')
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated macro editing. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{_base_project_stem(project_path)}.macro_replace_{timestamp}{project_path.suffix.lower()}'
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    manifest_path = out_dir / f'{project_copy.stem}.macro_replace.json'
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'macro_name': macro_name, 'expected_match_count': expected_match_count, 'resource_samples': [], 'notices': [], 'interaction': 'guarded native macro source replacement and compile on a disposable copy'}
    process = None
    main_hwnd: int | None = None
    error: str | None = None

    def wait_for_new_dialog(existing: set[int], phase: str) -> dict[str, Any]:
        deadline = time.monotonic() + dialog_timeout
        while time.monotonic() < deadline:
            _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], phase)
            candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing and item['class_name'] == '#32770']
            if candidates:
                return candidates[0]
            time.sleep(0.2)
        raise TimeoutError(f'No {phase} dialog appeared within {dialog_timeout} seconds')

    def open_macro_editor(macro_hwnd: int) -> tuple[int, str]:
        compiled_list = _child_by_control_id(macro_hwnd, 1014)['handle']
        uncompiled_list = _child_by_control_id(macro_hwnd, 1015)['handle']
        candidates: list[tuple[int, int, str]] = []
        for list_hwnd in (compiled_list, uncompiled_list):
            for index, item in enumerate(_listbox_items(list_hwnd)):
                if _macro_list_item_name(item).casefold() == macro_name.casefold():
                    candidates.append((list_hwnd, index, item))
        if len(candidates) != 1:
            available = [_macro_list_item_name(item) for list_hwnd in (compiled_list, uncompiled_list) for item in _listbox_items(list_hwnd)]
            raise LookupError(f'Expected one macro named {macro_name!r}, found {len(candidates)}; available macros: {available}')
        list_hwnd, index, item = candidates[0]
        selected = _send_message_timeout(list_hwnd, LB_SETCURSEL, index)
        if selected != index:
            raise RuntimeError(f'Macro ListBox selection failed: requested {index}, returned {selected}')
        existing = {entry['handle'] for entry in _top_level_window_details(process.pid)}
        _click_native_button(_child_by_control_id(macro_hwnd, 3)['handle'])
        editor = wait_for_new_dialog(existing, 'macro_source_editor')
        return (int(editor['handle']), item)
    try:
        popen = subprocess.Popen([str(executable_path), str(project_copy)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(popen.pid)
        result['pid'] = process.pid
        main_hwnd = _wait_for_main_window(process, project_copy.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        time.sleep(1.0)
        existing = {item['handle'] for item in _top_level_window_details(process.pid)}
        _post_editor_command(main_hwnd, MACRO_EDITOR_COMMAND_ID)
        macro_dialog = wait_for_new_dialog(existing, 'macro_editor')
        macro_hwnd = int(macro_dialog['handle'])
        result['macro_dialog'] = macro_dialog
        editor_hwnd, macro_item = open_macro_editor(macro_hwnd)
        result['macro_list_item'] = macro_item
        result['editor'] = next((item for item in _top_level_window_details(process.pid) if item['handle'] == editor_hwnd))
        source_hwnd = _child_by_control_id(editor_hwnd, 1019)['handle']
        source_before = _control_text(source_hwnd, max_chars=1024 * 1024)
        match_count = source_before.count(old_text)
        result['match_count_before'] = match_count
        if match_count != expected_match_count:
            raise RuntimeError(f'Macro replacement match-count guard failed: expected {expected_match_count}, found {match_count}')
        source_after = source_before.replace(old_text, new_text)
        artifact_macro = hashlib.sha256(macro_name.encode('utf8')).hexdigest()[:16]
        before_path = out_dir / f'{project_copy.stem}.{artifact_macro}.before.txt'
        after_path = out_dir / f'{project_copy.stem}.{artifact_macro}.after.txt'
        before_path.write_text(source_before, encoding='utf-8')
        after_path.write_text(source_after, encoding='utf-8')
        result['source_before_path'] = str(before_path)
        result['source_after_path'] = str(after_path)
        result['source_before_sha256'] = _sha256(before_path)
        result['source_after_sha256'] = _sha256(after_path)
        _set_native_text(source_hwnd, source_after)
        if _control_text(source_hwnd, max_chars=1024 * 1024) != source_after:
            raise RuntimeError('Macro source write verification failed')
        capture = _capture_window(editor_hwnd, out_dir / f'{project_copy.stem}.macro_editor.png')
        if capture:
            result['editor_screenshot_path'] = capture
        _click_native_button(_child_by_control_id(editor_hwnd, 1011)['handle'])
        error_list_hwnd = _child_by_control_id(editor_hwnd, 1007)['handle']
        compile_deadline = time.monotonic() + dialog_timeout
        compile_items: list[str] = []
        compile_summary = None
        while time.monotonic() < compile_deadline:
            compile_items = _listbox_items(error_list_hwnd)
            compile_summary = _macro_compile_summary(compile_items)
            if compile_summary is not None:
                break
            time.sleep(0.25)
        result['compile_messages'] = compile_items
        result['compile_summary'] = compile_summary
        if compile_summary is None:
            raise RuntimeError('Macro compiler did not return an error/warning summary')
        if compile_summary['errors'] != 0:
            raise RuntimeError(f"Macro compile failed with {compile_summary['errors']} error(s)")
        _click_native_button(_child_by_control_id(editor_hwnd, 1012)['handle'])
        close_deadline = time.monotonic() + 5.0
        while time.monotonic() < close_deadline:
            if editor_hwnd not in {item['handle'] for item in _top_level_window_details(process.pid)}:
                break
            time.sleep(0.2)
        else:
            raise RuntimeError('Macro source editor did not close after compile')
        verify_hwnd, _ = open_macro_editor(macro_hwnd)
        saved_source = _control_text(_child_by_control_id(verify_hwnd, 1019)['handle'], max_chars=1024 * 1024)
        result['saved_source_verified'] = saved_source == source_after
        if not result['saved_source_verified']:
            raise RuntimeError('Saved macro source did not match the compiled source')
        _click_native_button(_child_by_control_id(verify_hwnd, 1012)['handle'])
        time.sleep(0.5)
        _click_native_button(_child_by_control_id(macro_hwnd, 2)['handle'])
        time.sleep(0.5)
        _post_editor_command(main_hwnd, SAVE_PROJECT_COMMAND_ID)
        save_deadline = time.monotonic() + dialog_timeout
        stable_samples = 0
        last_hash = None
        while time.monotonic() < save_deadline:
            current_hash = _sha256(project_copy)
            if current_hash != copy_hash_before and current_hash == last_hash:
                stable_samples += 1
            else:
                stable_samples = 0
            if stable_samples >= 2:
                break
            last_hash = current_hash
            time.sleep(0.5)
        if _sha256(project_copy) == copy_hash_before:
            raise RuntimeError('Macro edit did not change the disposable project copy')
        result['ok'] = True
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        result['source_sha256_after'] = _sha256(project_path)
        result['source_unchanged'] = result['source_sha256_before'] == result['source_sha256_after']
        result['copy_sha256_after'] = _sha256(project_copy) if project_copy.exists() else None
        result['copy_changed'] = result['copy_sha256_before'] != result['copy_sha256_after']
        result['ok'] = bool(result['ok'] and result['source_unchanged'] and result['copy_changed'])
        if error:
            result['error'] = error
        if process is not None:
            result['forced_cleanup'] = _close_owned_process(process, main_hwnd)
        result['finished_at'] = datetime.now().isoformat(timespec='seconds')
        result['manifest_path'] = str(manifest_path)
        manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result

def find_easybuilder_address_references(project_path: Path, out_dir: Path, *, device: str, address: str, address_kind: str='bit', address_type: str | None=None, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=20.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Find exact project-wide address references without modifying the project."""
    _require_windows()
    import psutil
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not str(device).strip() or not str(address).strip():
        raise ValueError('device and address must contain text')
    if address_kind not in {'bit', 'word'}:
        raise ValueError('address_kind must be bit or word')
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated address search. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{_base_project_stem(project_path)}.address_find_{timestamp}{project_path.suffix.lower()}'
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    manifest_path = out_dir / f'{project_copy.stem}.address_find.json'
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'query': {'device': str(device), 'address_kind': address_kind, 'address_type': address_type, 'address': str(address)}, 'columns': ['location', 'name', 'address'], 'rows': [], 'resource_samples': [], 'notices': [], 'interaction': 'read-only EasyBuilder project-wide address search on a disposable copy'}
    process = None
    main_hwnd: int | None = None
    error: str | None = None
    try:
        popen = subprocess.Popen([str(executable_path), str(project_copy)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(popen.pid)
        result['pid'] = process.pid
        main_hwnd = _wait_for_main_window(process, project_copy.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        time.sleep(1.0)
        existing = {item['handle'] for item in _top_level_window_details(process.pid)}
        _post_editor_command(main_hwnd, FIND_REPLACE_ADDRESS_COMMAND_ID)
        deadline = time.monotonic() + dialog_timeout
        dialog = None
        while time.monotonic() < deadline:
            candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing and item['class_name'] == '#32770']
            if candidates:
                dialog = candidates[0]
                break
            time.sleep(0.2)
        if dialog is None:
            raise TimeoutError('Find/replace address dialog did not appear')
        dialog_hwnd = int(dialog['handle'])
        result['dialog'] = dialog
        result['initial_controls'] = _summarize_native_controls(_child_window_details(dialog_hwnd))
        _select_combobox_text(_child_by_control_id(dialog_hwnd, 1646, visible_only=True), str(device))
        _click_native_button(_child_by_control_id(dialog_hwnd, 1610 if address_kind == 'bit' else 1611, visible_only=True)['handle'])
        time.sleep(0.75)
        controls = _child_window_details(dialog_hwnd)
        typed_address_control = [item for item in controls if item['control_id'] == 1081 and item['class_name'] == 'ComboBox' and item['visible']]
        if typed_address_control:
            if not address_type:
                raise ValueError(f"address_type is required for device {device!r}; available values: {_combobox_state(typed_address_control[0]['handle'])['items']}")
            _select_combobox_text(typed_address_control[0], address_type)
            _set_native_text(_child_by_control_id(dialog_hwnd, 1609, visible_only=True)['handle'], str(address))
        else:
            source_combo = _child_by_control_id(dialog_hwnd, 1048, visible_only=True)
            source_edits = [item for item in controls if item['control_id'] == 1001 and item['class_name'] == 'Edit' and item['visible'] and (item['parent'] == source_combo['handle'])]
            if len(source_edits) != 1:
                raise LookupError(f'Expected one symbolic source-address Edit, found {len(source_edits)}')
            _set_native_text(source_edits[0]['handle'], str(address))
        _click_native_button(_child_by_control_id(dialog_hwnd, 1605, visible_only=True)['handle'])
        time.sleep(1.5)
        listviews = [item for item in _child_window_details(dialog_hwnd) if item['class_name'] == 'SysListView32' and item['visible']]
        if len(listviews) != 1:
            raise LookupError(f'Expected one result ListView, found {len(listviews)}')
        rows = _read_listview_rows(listviews[0]['handle'], timeout=dialog_timeout)
        result['rows'] = _address_result_rows(rows)
        result['match_count'] = len(result['rows'])
        screenshot = _capture_window(dialog_hwnd, out_dir / f'{project_copy.stem}.address_find.png')
        if screenshot:
            result['screenshot_path'] = screenshot
        close_buttons = [item for item in _child_window_details(dialog_hwnd) if item['control_id'] == 2 and item['class_name'] == 'Button' and (item['parent'] == dialog_hwnd)]
        if len(close_buttons) != 1:
            raise LookupError(f'Expected one direct find-dialog close button, found {len(close_buttons)}')
        _click_native_button(close_buttons[0]['handle'])
        time.sleep(0.5)
        result['ok'] = True
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        result['source_sha256_after'] = _sha256(project_path)
        result['source_unchanged'] = result['source_sha256_before'] == result['source_sha256_after']
        result['copy_sha256_after'] = _sha256(project_copy) if project_copy.exists() else None
        result['copy_unchanged'] = result['copy_sha256_before'] == result['copy_sha256_after']
        result['ok'] = bool(result['ok'] and result['source_unchanged'] and result['copy_unchanged'])
        if error:
            result['error'] = error
        if process is not None:
            result['forced_cleanup'] = _close_owned_process(process, main_hwnd)
        result['finished_at'] = datetime.now().isoformat(timespec='seconds')
        result['manifest_path'] = str(manifest_path)
        manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result

def replace_easybuilder_address_references(project_path: Path, out_dir: Path, *, source_device: str, source_address: str, target_device: str, target_address: str, expected_match_count: int, address_kind: str='bit', source_address_type: str | None=None, target_address_type: str | None=None, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=20.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Replace exact project-wide addresses after an exact match-count guard."""
    _require_windows()
    import psutil
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not all((str(value).strip() for value in (source_device, source_address, target_device, target_address))):
        raise ValueError('source and target device/address values must contain text')
    if address_kind not in {'bit', 'word'}:
        raise ValueError('address_kind must be bit or word')
    if not isinstance(expected_match_count, int) or expected_match_count < 1:
        raise ValueError('expected_match_count must be a positive integer')
    if str(source_device).casefold() == str(target_device).casefold() and str(source_address).casefold() == str(target_address).casefold() and (str(source_address_type or '').casefold() == str(target_address_type or '').casefold()):
        raise ValueError('source and target addresses must differ')
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated address replacement. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{_base_project_stem(project_path)}.address_replace_{timestamp}{project_path.suffix.lower()}'
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    manifest_path = out_dir / f'{project_copy.stem}.address_replace.json'
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'source': {'device': str(source_device), 'address_kind': address_kind, 'address_type': source_address_type, 'address': str(source_address)}, 'target': {'device': str(target_device), 'address_kind': address_kind, 'address_type': target_address_type, 'address': str(target_address)}, 'expected_match_count': expected_match_count, 'matches_before': [], 'resource_samples': [], 'notices': [], 'interaction': 'guarded EasyBuilder project-wide address replacement on a disposable copy'}
    process = None
    main_hwnd: int | None = None
    error: str | None = None

    def wait_for_new_dialog(existing: set[int], phase: str) -> dict[str, Any]:
        deadline = time.monotonic() + dialog_timeout
        while time.monotonic() < deadline:
            _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], phase)
            candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing and item['class_name'] == '#32770']
            if candidates:
                return candidates[0]
            time.sleep(0.2)
        raise TimeoutError(f'No {phase} dialog appeared within {dialog_timeout} seconds')

    def visible_edits(dialog_hwnd: int, control_id: int) -> list[dict[str, Any]]:
        return [item for item in _child_window_details(dialog_hwnd) if item['control_id'] == control_id and item['class_name'] == 'Edit' and item['visible']]
    try:
        popen = subprocess.Popen([str(executable_path), str(project_copy)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(popen.pid)
        result['pid'] = process.pid
        main_hwnd = _wait_for_main_window(process, project_copy.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        time.sleep(1.0)
        existing = {item['handle'] for item in _top_level_window_details(process.pid)}
        _post_editor_command(main_hwnd, FIND_REPLACE_ADDRESS_COMMAND_ID)
        dialog = wait_for_new_dialog(existing, 'find_replace_address')
        dialog_hwnd = int(dialog['handle'])
        result['dialog'] = dialog
        _select_combobox_text(_child_by_control_id(dialog_hwnd, 1646, visible_only=True), str(source_device))
        _click_native_button(_child_by_control_id(dialog_hwnd, 1610 if address_kind == 'bit' else 1611, visible_only=True)['handle'])
        time.sleep(0.75)
        source_type_controls = [item for item in _child_window_details(dialog_hwnd) if item['control_id'] == 1081 and item['class_name'] == 'ComboBox' and item['visible']]
        if source_type_controls:
            if not source_address_type:
                raise ValueError('source_address_type is required for the source device')
            _select_combobox_text(source_type_controls[0], source_address_type)
            _set_native_text(_child_by_control_id(dialog_hwnd, 1609, visible_only=True)['handle'], str(source_address))
        else:
            source_combo = _child_by_control_id(dialog_hwnd, 1048, visible_only=True)
            edits = [item for item in visible_edits(dialog_hwnd, 1001) if item['parent'] == source_combo['handle']]
            if len(edits) != 1:
                raise LookupError(f'Expected one symbolic source Edit, found {len(edits)}')
            _set_native_text(edits[0]['handle'], str(source_address))
        _select_combobox_text(_child_by_control_id(dialog_hwnd, 1647, visible_only=True), str(target_device))
        time.sleep(0.75)
        target_type_controls = [item for item in _child_window_details(dialog_hwnd) if item['control_id'] == 1084 and item['class_name'] == 'ComboBox' and item['visible']]
        if target_type_controls:
            if not target_address_type:
                raise ValueError('target_address_type is required for the target device')
            _select_combobox_text(target_type_controls[0], target_address_type)
            _set_native_text(_child_by_control_id(dialog_hwnd, 1492, visible_only=True)['handle'], str(target_address))
        else:
            target_combo = _child_by_control_id(dialog_hwnd, 1049, visible_only=True)
            edits = [item for item in visible_edits(dialog_hwnd, 1001) if item['parent'] == target_combo['handle']]
            if len(edits) != 1:
                raise LookupError(f'Expected one symbolic target Edit, found {len(edits)}')
            _set_native_text(edits[0]['handle'], str(target_address))
            validation = [item for item in _child_window_details(dialog_hwnd) if item['control_id'] == 1897 and item['class_name'] == 'Button' and item['visible']]
            if validation and _send_message_timeout(validation[0]['handle'], BM_GETCHECK) != 1:
                _click_native_button(validation[0]['handle'])
        if source_type_controls:
            src_edit = _child_by_control_id(dialog_hwnd, 1609, visible_only=True)['handle']
            result['source_text_after_target_selection'] = _control_text(src_edit)
            _set_native_text(src_edit, str(source_address))
        _click_native_button(_child_by_control_id(dialog_hwnd, 1605, visible_only=True)['handle'])
        time.sleep(1.5)
        listviews = [item for item in _child_window_details(dialog_hwnd) if item['class_name'] == 'SysListView32' and item['visible']]
        if len(listviews) != 1:
            raise LookupError(f'Expected one result ListView, found {len(listviews)}')
        rows = _read_listview_rows(listviews[0]['handle'], timeout=dialog_timeout)
        result['matches_before'] = _address_result_rows(rows)
        if source_type_controls and any((row['address'].casefold() != f'{source_address_type}-{source_address}'.casefold() for row in result['matches_before'])):
            raise ValueError('Official search matched a different typed address; replacement cancelled')
        result['match_count_before'] = len(result['matches_before'])
        if result['match_count_before'] != expected_match_count:
            raise RuntimeError(f"Address replacement match-count guard failed: expected {expected_match_count}, found {result['match_count_before']}")
        before_capture = _capture_window(dialog_hwnd, out_dir / f'{project_copy.stem}.address_replace_before.png')
        if before_capture:
            result['before_screenshot_path'] = before_capture
        existing = {item['handle'] for item in _top_level_window_details(process.pid)}
        _click_native_button(_child_by_control_id(dialog_hwnd, 1608, visible_only=True)['handle'])
        confirmation = None
        confirmation_deadline = time.monotonic() + min(3.0, dialog_timeout)
        while time.monotonic() < confirmation_deadline:
            candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing and item['class_name'] == '#32770']
            if candidates:
                confirmation = candidates[0]
                break
            time.sleep(0.2)
        if confirmation is not None:
            confirmation_hwnd = int(confirmation['handle'])
            result['confirmation'] = confirmation
            result['confirmation_controls'] = _summarize_native_controls(_child_window_details(confirmation_hwnd))
            confirmation_buttons = [item for item in _child_window_details(confirmation_hwnd) if item['class_name'] == 'Button' and item['visible'] and item['enabled'] and (item['control_id'] in {1, 2, 6})]
            if len(confirmation_buttons) != 1:
                raise LookupError(f'Expected one address-replacement confirmation button, found {len(confirmation_buttons)}')
            _click_native_button(confirmation_buttons[0]['handle'])
        time.sleep(0.75)
        close_buttons = [item for item in _child_window_details(dialog_hwnd) if item['control_id'] == 2 and item['class_name'] == 'Button' and (item['parent'] == dialog_hwnd)]
        if len(close_buttons) != 1:
            raise LookupError(f'Expected one direct find-dialog close button, found {len(close_buttons)}')
        _click_native_button(close_buttons[0]['handle'])
        time.sleep(0.5)
        _post_editor_command(main_hwnd, SAVE_PROJECT_COMMAND_ID)
        save_deadline = time.monotonic() + dialog_timeout
        stable_samples = 0
        last_hash = None
        while time.monotonic() < save_deadline:
            current_hash = _sha256(project_copy)
            if current_hash != copy_hash_before and current_hash == last_hash:
                stable_samples += 1
            else:
                stable_samples = 0
            if stable_samples >= 2:
                break
            last_hash = current_hash
            time.sleep(0.5)
        if _sha256(project_copy) == copy_hash_before:
            raise RuntimeError('Address replacement did not change the disposable project copy')
        result['ok'] = True
    except Exception as exc:
        error = f'{type(exc).__name__}: {exc}'
    finally:
        result['source_sha256_after'] = _sha256(project_path)
        result['source_unchanged'] = result['source_sha256_before'] == result['source_sha256_after']
        result['copy_sha256_after'] = _sha256(project_copy) if project_copy.exists() else None
        result['copy_changed'] = result['copy_sha256_before'] != result['copy_sha256_after']
        result['ok'] = bool(result['ok'] and result['source_unchanged'] and result['copy_changed'])
        if error:
            result['error'] = error
        if process is not None:
            result['forced_cleanup'] = _close_owned_process(process, main_hwnd)
        result['finished_at'] = datetime.now().isoformat(timespec='seconds')
        result['manifest_path'] = str(manifest_path)
        manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result

def _macro_list_item_name(item: str) -> str:
    return item.rsplit('\t', 1)[-1].strip()

def _macro_compile_summary(items: list[str]) -> dict[str, int] | None:
    for item in reversed(items):
        match = re.search('(\\d+)\\s+error\\(s\\)\\s+(\\d+)\\s+warning\\(s\\)', item, flags=re.IGNORECASE)
        if match:
            return {'errors': int(match.group(1)), 'warnings': int(match.group(2))}
    return None

def _select_combobox_text(control: dict[str, Any], text: str) -> int:
    state = _combobox_state(control['handle'])
    normalized = str(text).strip().casefold()
    matches = [index for index, item in enumerate(state['items']) if item.strip().casefold() == normalized]
    if len(matches) != 1:
        raise LookupError(f"Expected one ComboBox item {text!r}, found {len(matches)} in {state['items']}")
    _select_combobox_index_with_keys(control, matches[0])
    after = _combobox_state(control['handle'])
    if after['selected_text'].strip().casefold() != normalized:
        raise RuntimeError(f'ComboBox text verification failed for {text!r}')
    return matches[0]

def _read_listview_rows(listview_hwnd: int, *, timeout: float=20.0, max_rows: int=10000) -> list[list[str]]:
    """Read a native SysListView32 in a bounded helper process."""
    code = '\nimport json\nimport sys\nfrom pywinauto import Desktop\n\nview = Desktop(backend="win32").window(handle=int(sys.argv[1])).wrapper_object()\nmax_rows = int(sys.argv[2])\ncount = int(view.item_count())\nif count < 0 or count > max_rows:\n    raise RuntimeError(f"ListView row count out of range: {count}")\ncolumns = int(view.column_count())\nrows = [\n    [view.get_item(row, column).text() for column in range(columns)]\n    for row in range(count)\n]\nprint(json.dumps(rows, ensure_ascii=True))\n'
    environment = os.environ.copy()
    environment['PYTHONUTF8'] = '1'
    completed = subprocess.run([sys.executable, '-c', code, str(listview_hwnd), str(max_rows)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace', timeout=timeout, env=environment, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if completed.returncode != 0:
        raise RuntimeError('ListView reader failed: ' + completed.stderr.strip()[-1000:])
    value = json.loads(completed.stdout.strip().splitlines()[-1])
    return [[str(cell) for cell in row] for row in value]

def _address_result_rows(rows: list[list[str]]) -> list[dict[str, str]]:
    if any((len(row) != 3 for row in rows)):
        raise RuntimeError('Address search returned an unexpected result shape')
    return [dict(zip(('location', 'name', 'address'), row, strict=True)) for row in rows if row[0].strip() and row[2].strip()]

def inspect_easybuilder_object_dialog(project_path: Path, out_dir: Path, query: str, *, match_index: int=0, use_foreground_input: bool=False, multiline_alignment: str | None=None, font_size: int | None=None, move_x: int=0, move_y: int=0, preserve_visual_center: bool=False, include_control_inventory: bool=True, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Open one OCR-located object's dialog on a disposable project copy."""
    _require_windows()
    import psutil
    from PIL import Image
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    if memory_limit_mb < 512:
        raise ValueError('memory_limit_mb must be at least 512')
    alignment_indexes = {'left': 0, 'center': 1, 'right': 2}
    if multiline_alignment is not None and multiline_alignment not in alignment_indexes:
        raise ValueError('multiline_alignment must be one of: left, center, right')
    if font_size is not None and (not 5 <= font_size <= 255):
        raise ValueError('font_size must be between 5 and 255')
    if not -500 <= move_x <= 500 or not -500 <= move_y <= 500:
        raise ValueError('move_x and move_y must be between -500 and 500')
    modification_requested = multiline_alignment is not None or font_size is not None or move_x != 0 or (move_y != 0)
    if preserve_visual_center and multiline_alignment is None and (font_size is None):
        raise ValueError('preserve_visual_center requires a font size or alignment property change')
    if modification_requested and (not use_foreground_input):
        raise ValueError('Object modification requires use_foreground_input=True so EasyBuilder selects only the OCR-located object')
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated object inspection. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{project_path.stem}.object_probe_{timestamp}{project_path.suffix.lower()}'
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    result_path = out_dir / f'{project_copy.stem}.object.json'
    editor_screenshot = out_dir / f'{project_copy.stem}.editor.png'
    post_click_screenshot = out_dir / f'{project_copy.stem}.post_click.png'
    dialog_screenshot = out_dir / f'{project_copy.stem}.dialog.png'
    modified_dialog_screenshot = out_dir / f'{project_copy.stem}.dialog_modified.png'
    post_property_screenshot = out_dir / f'{project_copy.stem}.post_property.png'
    moved_screenshot = out_dir / f'{project_copy.stem}.moved.png'
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'query': query, 'match_index': match_index, 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'requested_changes': {'multiline_alignment': multiline_alignment, 'font_size': font_size, 'move_x': move_x, 'move_y': move_y, 'preserve_visual_center': preserve_visual_center}, 'resource_samples': [], 'notices': [], 'interaction': 'OCR-located target-window double click; no system mouse movement'}
    process = None
    main_hwnd: int | None = None
    dialog_hwnd: int | None = None
    try:
        popen = subprocess.Popen([str(executable_path), str(project_copy)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(popen.pid)
        result['pid'] = process.pid
        main_hwnd = _wait_for_main_window(process, project_copy.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        for _ in range(8):
            startup_dialogs = _close_known_startup_dialogs(process.pid)
            if not startup_dialogs:
                break
            result['notices'].extend(startup_dialogs)
            time.sleep(0.5)
        else:
            raise RuntimeError('A known EasyBuilder startup dialog could not be dismissed')
        time.sleep(1.0)
        screenshot = _capture_window(main_hwnd, editor_screenshot)
        if not screenshot:
            raise RuntimeError('Could not capture the EasyBuilder editor window')
        ocr = read_image_text(editor_screenshot)
        if ocr.get('error'):
            raise RuntimeError(f"Editor OCR failed: {ocr['error']}")
        match = _find_ocr_match(ocr, query, match_index)
        result['ocr_match'] = match
        controls = _child_window_details(main_hwnd)
        views = [item for item in controls if item['class_name'] == 'AfxFrameOrView140u' and item['visible']]
        if len(views) != 1:
            raise RuntimeError(f'Expected one visible EasyBuilder screen view, found {len(views)}')
        view = views[0]
        result['screen_view'] = view
        main_rect = _window_rect(main_hwnd)
        with Image.open(editor_screenshot) as image:
            image_width, image_height = image.size
        main_width = main_rect[2] - main_rect[0]
        main_height = main_rect[3] - main_rect[1]
        if main_width <= 0 or main_height <= 0:
            raise RuntimeError(f'Invalid EasyBuilder window rectangle: {main_rect}')
        scale_x = image_width / main_width
        scale_y = image_height / main_height
        center_x, center_y = match['selected']['center']
        view_image_left = (view['rect'][0] - main_rect[0]) * scale_x
        view_image_top = (view['rect'][1] - main_rect[1]) * scale_y
        client_x = round(center_x - view_image_left)
        client_y = round(center_y - view_image_top)
        result['coordinate_mapping'] = {'editor_image_size': [image_width, image_height], 'main_window_rect': main_rect, 'scale': [scale_x, scale_y], 'view_image_origin': [round(view_image_left, 3), round(view_image_top, 3)], 'view_client_point': [client_x, client_y], 'coordinate_space': 'physical pixels used by the target EasyBuilder view'}
        existing_handles = {item['handle'] for item in _top_level_window_details(process.pid)}
        user32 = _user32()
        activation_succeeded = bool(user32.SetForegroundWindow(main_hwnd))
        result['foreground_activation_succeeded'] = activation_succeeded
        time.sleep(0.3)
        if use_foreground_input:
            screen_x = round(main_rect[0] + center_x / scale_x)
            screen_y = round(main_rect[1] + center_y / scale_y)
            result['foreground_input'] = _foreground_double_click_restore_cursor(main_hwnd, view['handle'], screen_x, screen_y)
            result['interaction'] = 'opt-in foreground OCR double click with cursor restoration on a disposable copy'
        else:
            _post_client_double_click(view['handle'], client_x, client_y)
        time.sleep(0.5)
        post_click_capture = _capture_window(main_hwnd, post_click_screenshot)
        if post_click_capture:
            result['post_click_screenshot_path'] = post_click_capture
        immediate_candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing_handles and item['class_name'] == '#32770']
        if not immediate_candidates:
            _post_editor_command(main_hwnd, OBJECT_PROPERTIES_COMMAND_ID)
            result['property_command_fallback'] = {'used': True, 'command_id': OBJECT_PROPERTIES_COMMAND_ID, 'reason': 'OCR input selected the object but did not open its dialog directly'}
        else:
            result['property_command_fallback'] = {'used': False}
        deadline = time.monotonic() + dialog_timeout
        while time.monotonic() < deadline:
            _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], 'object_dialog')
            result['notices'].extend(_close_known_startup_dialogs(process.pid))
            candidates = [item for item in _top_level_window_details(process.pid) if item['handle'] not in existing_handles and item['class_name'] == '#32770']
            if candidates:
                dialog = candidates[0]
                dialog_hwnd = dialog['handle']
                result['dialog'] = dialog
                dialog_controls = _child_window_details(dialog_hwnd)
                if include_control_inventory:
                    result['dialog_controls'] = dialog_controls
                result['dialog_control_summary'] = _summarize_native_controls(dialog_controls)
                value_controls = dialog_controls
                if not include_control_inventory:
                    relevant_ids = {1283, 1547, 1439, 1782, 1051, 1780, 1781, 2783}
                    value_controls = [item for item in dialog_controls if item.get('control_id') in relevant_ids]
                result['property_control_values_before'] = _standard_control_values(value_controls) if include_control_inventory else _compact_control_values(value_controls)
                captured = _capture_window(dialog_hwnd, dialog_screenshot)
                if captured:
                    result['dialog_screenshot_path'] = captured
                break
            time.sleep(0.25)
        if not result['ok']:
            if not dialog_hwnd:
                raise TimeoutError(f'No object property dialog appeared within {dialog_timeout} seconds')
        if modification_requested:
            applied_changes: dict[str, Any] = {}
            if font_size is not None:
                size_control = _child_by_control_id(dialog_hwnd, 1439, visible_only=True)
                before_size = _combobox_state(size_control['handle'])
                size_matches = [index for index, item in enumerate(before_size['items']) if item.strip() == str(font_size)]
                if len(size_matches) != 1:
                    raise LookupError(f'Font size {font_size} is not a unique option in the EasyBuilder dialog')
                _set_combobox_index(size_control, size_matches[0])
                after_size = _combobox_state(size_control['handle'])
                if after_size['selected_index'] != size_matches[0]:
                    raise RuntimeError('Font size verification failed')
                applied_changes['font_size'] = {'before': before_size['selected_text'], 'after': after_size['selected_text'], 'requested': font_size}
            if multiline_alignment is not None:
                alignment_control = _child_by_control_id(dialog_hwnd, 1051, visible_only=True)
                before_alignment = _combobox_state(alignment_control['handle'])
                target_index = alignment_indexes[multiline_alignment]
                _set_combobox_index(alignment_control, target_index)
                after_alignment = _combobox_state(alignment_control['handle'])
                if after_alignment['selected_index'] != target_index:
                    raise RuntimeError(f"Alignment verification failed: expected index {target_index}, got {after_alignment['selected_index']}")
                applied_changes['multiline_alignment'] = {'before_index': before_alignment['selected_index'], 'after_index': after_alignment['selected_index'], 'requested': multiline_alignment}
            after_controls = _child_window_details(dialog_hwnd)
            if not include_control_inventory:
                relevant_ids = {1283, 1547, 1439, 1782, 1051, 1780, 1781, 2783}
                after_controls = [item for item in after_controls if item.get('control_id') in relevant_ids]
            result['property_control_values_after'] = _standard_control_values(after_controls) if include_control_inventory else _compact_control_values(after_controls)
            result['applied_changes'] = applied_changes
            captured = _capture_window(dialog_hwnd, modified_dialog_screenshot)
            if captured:
                result['modified_dialog_screenshot_path'] = captured
            ok_button = _child_by_control_id(dialog_hwnd, 1, visible_only=True)
            _click_native_button(ok_button['handle'])
            close_deadline = time.monotonic() + dialog_timeout
            while _user32().IsWindow(dialog_hwnd) and time.monotonic() < close_deadline:
                time.sleep(0.1)
            if _user32().IsWindow(dialog_hwnd):
                raise TimeoutError('Object property dialog did not close after OK')
            dialog_hwnd = None
            effective_move_x = move_x
            effective_move_y = move_y
            if preserve_visual_center:
                time.sleep(0.5)
                captured = _capture_window(main_hwnd, post_property_screenshot)
                if not captured:
                    raise RuntimeError('Could not capture the editor after applying text properties')
                result['post_property_screenshot_path'] = captured
                post_property_ocr = read_image_text(post_property_screenshot)
                if post_property_ocr.get('error'):
                    raise RuntimeError(f"Post-property editor OCR failed: {post_property_ocr['error']}")
                post_property_match = _find_ocr_match(post_property_ocr, query, match_index)
                before_center = match['selected']['center']
                after_center = post_property_match['selected']['center']
                auto_move_x = round(before_center[0] - after_center[0])
                auto_move_y = round(before_center[1] - after_center[1])
                effective_move_x += auto_move_x
                effective_move_y += auto_move_y
                if not -500 <= effective_move_x <= 500 or not -500 <= effective_move_y <= 500:
                    raise ValueError('Automatic visual-center compensation exceeds the 500-pixel movement limit')
                applied_changes['visual_center_compensation'] = {'before_center': before_center, 'after_property_center': after_center, 'automatic_move': {'x': auto_move_x, 'y': auto_move_y}, 'explicit_move': {'x': move_x, 'y': move_y}}
            movement_commands = [MOVE_OBJECT_RIGHT_COMMAND_ID if effective_move_x > 0 else MOVE_OBJECT_LEFT_COMMAND_ID] * abs(effective_move_x)
            movement_commands.extend([MOVE_OBJECT_DOWN_COMMAND_ID if effective_move_y > 0 else MOVE_OBJECT_UP_COMMAND_ID] * abs(effective_move_y))
            for index, command_id in enumerate(movement_commands, start=1):
                _post_editor_command(main_hwnd, command_id)
                if index % 25 == 0:
                    time.sleep(0.05)
            if movement_commands:
                time.sleep(0.5)
                applied_changes['move'] = {'x': effective_move_x, 'y': effective_move_y, 'command_count': len(movement_commands)}
            captured = _capture_window(main_hwnd, moved_screenshot)
            if captured:
                result['moved_screenshot_path'] = captured
            _post_editor_command(main_hwnd, SAVE_PROJECT_COMMAND_ID)
            save_deadline = time.monotonic() + dialog_timeout
            while time.monotonic() < save_deadline:
                current_hash = _sha256(project_copy)
                if current_hash != copy_hash_before:
                    result['saved_copy_sha256'] = current_hash
                    result['saved'] = True
                    break
                time.sleep(0.25)
            if not result.get('saved'):
                raise TimeoutError('Project copy hash did not change after save command')
        result['ok'] = True
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        if dialog_hwnd:
            _user32().PostMessageW(dialog_hwnd, WM_CLOSE, 0, 0)
            time.sleep(0.3)
        result['forced_cleanup'] = _close_owned_process(process, main_hwnd) if process is not None else False
        result['source_sha256_after'] = _sha256(project_path)
        result['copy_sha256_after'] = _sha256(project_copy)
        result['source_unchanged'] = result['source_sha256_after'] == source_hash_before
        result['copy_unchanged'] = result['copy_sha256_after'] == copy_hash_before
        result['result_path'] = str(result_path)
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result

def modify_easybuilder_text_object(project_path: Path, out_dir: Path, query: str, *, match_index: int=0, multiline_alignment: str | None=None, font_size: int | None=None, move_x: int=0, move_y: int=0, preserve_visual_center: bool=False, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Modify one OCR-located text object on an isolated EasyBuilder project copy."""
    if multiline_alignment is None and font_size is None and (move_x == 0) and (move_y == 0):
        raise ValueError('At least one text property or movement change is required')
    return inspect_easybuilder_object_dialog(project_path, out_dir, query, match_index=match_index, use_foreground_input=True, multiline_alignment=multiline_alignment, font_size=font_size, move_x=move_x, move_y=move_y, preserve_visual_center=preserve_visual_center, include_control_inventory=False, executable_path=executable_path, load_timeout=load_timeout, dialog_timeout=dialog_timeout, memory_limit_mb=memory_limit_mb, min_available_memory_mb=min_available_memory_mb)

def inventory_easybuilder_windows(project_path: Path, out_dir: Path, *, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, max_pages: int=32, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Inventory EasyBuilder window IDs through the bounded Window Preview pane."""
    _require_windows()
    import psutil
    from PIL import Image
    project_path = Path(project_path).resolve()
    out_dir = Path(out_dir).resolve()
    executable_path = Path(executable_path).resolve()
    if project_path.suffix.lower() not in {'.cmtp', '.emtp'}:
        raise ValueError(f'Expected a .cmtp or .emtp project: {project_path}')
    if not project_path.is_file():
        raise FileNotFoundError(project_path)
    if not executable_path.is_file():
        raise FileNotFoundError(executable_path)
    if not 1 <= max_pages <= 64:
        raise ValueError('max_pages must be between 1 and 64')
    if memory_limit_mb < 512:
        raise ValueError('memory_limit_mb must be at least 512')
    running = _running_easybuilder_processes(executable_path)
    if running:
        raise RuntimeError(f'EasyBuilder Pro is already running; close it before isolated window inventory. Processes: {running}')
    out_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    project_copy = out_dir / f'{project_path.stem}.window_inventory_{timestamp}{project_path.suffix.lower()}'
    shutil.copy2(project_path, project_copy)
    source_hash_before = _sha256(project_path)
    copy_hash_before = _sha256(project_copy)
    result_path = out_dir / f'{project_copy.stem}.windows.json'
    report_path = out_dir / f'{project_copy.stem}.windows.md'
    result: dict[str, Any] = {'ok': False, 'source_project': str(project_path), 'project_copy': str(project_copy), 'source_sha256_before': source_hash_before, 'copy_sha256_before': copy_hash_before, 'max_pages': max_pages, 'pages': [], 'windows': [], 'resource_samples': [], 'notices': [], 'foreground_inputs': [], 'interaction': 'one cursor-restored pane-tab click when needed, native scrollbar paging, bounded local OCR, no project save'}
    process = None
    main_hwnd: int | None = None
    try:
        popen = subprocess.Popen([str(executable_path), str(project_copy)], cwd=str(executable_path.parent), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        process = psutil.Process(popen.pid)
        result['pid'] = process.pid
        main_hwnd = _wait_for_main_window(process, project_copy.name, load_timeout, memory_limit_mb, min_available_memory_mb, result['resource_samples'], result['notices'])
        for _ in range(8):
            startup_dialogs = _close_known_startup_dialogs(process.pid)
            if not startup_dialogs:
                break
            result['notices'].extend(startup_dialogs)
            time.sleep(0.5)
        time.sleep(1.0)
        controls = _child_window_details(main_hwnd)
        panes = [item for item in controls if item['control_id'] in {2282, 2287, 2288}]
        active_panes = [item for item in panes if item['visible']]
        if len(active_panes) != 1:
            raise RuntimeError(f'Expected one active left pane, found {len(active_panes)}')
        if active_panes[0]['control_id'] != 2288:
            pane = active_panes[0]
            result['foreground_inputs'].append(_foreground_click_restore_cursor(main_hwnd, main_hwnd, pane['rect'][0] + 125, pane['rect'][3] + 12))
            time.sleep(1.0)
        controls = _child_window_details(main_hwnd)
        preview_panes = [item for item in controls if item['control_id'] == 2288 and item['visible']]
        if len(preview_panes) != 1:
            raise RuntimeError(f'Expected one visible Window Preview pane, found {len(preview_panes)}')
        preview = preview_panes[0]
        scrollbars = [item for item in controls if item['class_name'] == 'ScrollBar' and item['control_id'] == 6 and item['visible'] and (item['rect'][0] >= preview['rect'][2] - 20) and (item['rect'][2] <= preview['rect'][2] + 2)]
        if len(scrollbars) != 1:
            raise RuntimeError(f'Expected one Window Preview vertical scrollbar, found {len(scrollbars)}')
        scrollbar = scrollbars[0]
        result['preview_pane'] = preview
        result['scrollbar'] = scrollbar
        _user32().PostMessageW(scrollbar['parent'], WM_VSCROLL, SB_TOP, scrollbar['handle'])
        time.sleep(0.5)
        merged: dict[int, dict[str, Any]] = {}
        prior_signature: tuple[int, ...] | None = None
        for page_index in range(max_pages):
            _check_resources(process, memory_limit_mb, min_available_memory_mb, result['resource_samples'], f'window_preview_page_{page_index + 1}')
            screenshot_path = out_dir / f'{project_copy.stem}.preview_{page_index + 1:02d}.png'
            captured = _capture_window(preview['handle'], screenshot_path)
            if not captured:
                raise RuntimeError(f'Could not capture Window Preview page {page_index + 1}')
            full_ocr = read_image_text(screenshot_path)
            with Image.open(screenshot_path) as image:
                strip_width = max(42, round(image.width * 0.2))
                strip = image.crop((0, 0, strip_width, image.height)).resize((strip_width * 4, image.height * 4), Image.Resampling.LANCZOS)
            id_strip_path = out_dir / f'{project_copy.stem}.preview_{page_index + 1:02d}_ids.png'
            strip.save(id_strip_path)
            id_strip_ocr = read_image_text(id_strip_path)
            entries = _parse_window_preview_ocr(full_ocr, id_strip_ocr)
            signature = tuple((item['window_id'] for item in entries))
            new_ids = []
            for entry in entries:
                window_id = entry['window_id']
                if window_id not in merged:
                    merged[window_id] = {'window_id': window_id, 'display_id': entry['display_id'], 'labels': [], 'preview_pages': []}
                    new_ids.append(window_id)
                for label in entry['labels']:
                    if label not in merged[window_id]['labels']:
                        merged[window_id]['labels'].append(label)
                merged[window_id]['preview_pages'].append(page_index + 1)
            result['pages'].append({'page': page_index + 1, 'screenshot_path': str(screenshot_path), 'id_strip_path': str(id_strip_path), 'window_ids': list(signature), 'new_window_ids': new_ids, 'ocr_texts': full_ocr.get('texts', [])})
            if prior_signature == signature or (page_index > 0 and (not new_ids)):
                result['stopped_reason'] = 'preview_page_repeated'
                break
            prior_signature = signature
            if not _user32().PostMessageW(scrollbar['parent'], WM_VSCROLL, SB_PAGEDOWN, scrollbar['handle']):
                raise ctypes.WinError(ctypes.get_last_error())
            time.sleep(0.5)
        else:
            result['stopped_reason'] = 'max_pages_reached'
        result['windows'] = [merged[key] for key in sorted(merged)]
        result['window_count'] = len(result['windows'])
        result['ok'] = bool(result['windows'])
    except Exception as exc:
        result['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        result['forced_cleanup'] = _close_owned_process(process, main_hwnd) if process is not None else False
        result['source_sha256_after'] = _sha256(project_path)
        result['copy_sha256_after'] = _sha256(project_copy)
        result['source_unchanged'] = result['source_sha256_after'] == source_hash_before
        result['copy_unchanged'] = result['copy_sha256_after'] == copy_hash_before
        result['result_path'] = str(result_path)
        result['report_path'] = str(report_path)
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        lines = ['# EasyBuilder Window Inventory', '', f"- OK: `{result.get('ok', False)}`", f"- Window count: `{result.get('window_count', 0)}`", f"- Preview pages: `{len(result.get('pages', []))}`", f"- Source unchanged: `{result.get('source_unchanged', False)}`", '', '| ID | OCR labels |', '|---:|---|']
        lines.extend((f"| {item['display_id']} | {' / '.join(item['labels'])} |" for item in result.get('windows', [])))
        report_path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return result

def modify_easybuilder_text_object_by_id(project_path: Path, out_dir: Path, object_id: str, *, window_id: int | None=None, window_max_pages: int=16, multiline_alignment: str | None=None, font_size: int | None=None, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Modify one exact text object ID through EasyBuilder's native object list."""
    if multiline_alignment is None and font_size is None:
        raise ValueError('At least one text property change is required')
    result = inspect_easybuilder_command_route(project_path, out_dir, object_id=object_id, window_id=window_id, window_max_pages=window_max_pages, multiline_alignment=multiline_alignment, font_size=font_size, executable_path=executable_path, load_timeout=load_timeout, dialog_timeout=dialog_timeout, memory_limit_mb=memory_limit_mb, min_available_memory_mb=min_available_memory_mb)
    keys = ('ok', 'source_project', 'project_copy', 'requested_object_id', 'requested_window_id', 'window_activation', 'selected_object', 'requested_changes', 'applied_changes', 'property_modified_screenshot_path', 'saved', 'saved_copy_sha256', 'source_sha256_before', 'source_sha256_after', 'source_unchanged', 'copy_sha256_before', 'copy_sha256_after', 'copy_unchanged', 'forced_cleanup', 'result_path', 'error')
    return {key: result[key] for key in keys if key in result}

def modify_easybuilder_object_properties(project_path: Path, out_dir: Path, object_id: str, property_tab_index: int, edits: list[dict[str, Any]], *, window_id: int | None=None, window_max_pages: int=16, executable_path: Path=DEFAULT_EBPRO_PATH, load_timeout: float=120.0, dialog_timeout: float=15.0, memory_limit_mb: int=2048, min_available_memory_mb: int=1024) -> dict[str, Any]:
    """Modify verified UIA controls on one exact object's property tab."""
    normalized = _validate_property_edits(edits)
    result = inspect_easybuilder_command_route(project_path, out_dir, object_id=object_id, window_id=window_id, window_max_pages=window_max_pages, property_tab_index=property_tab_index, property_edits=normalized, executable_path=executable_path, load_timeout=load_timeout, dialog_timeout=dialog_timeout, memory_limit_mb=memory_limit_mb, min_available_memory_mb=min_available_memory_mb)
    keys = ('ok', 'source_project', 'project_copy', 'requested_object_id', 'requested_window_id', 'window_activation', 'selected_object', 'property_tab_index', 'requested_changes', 'property_uia_edit', 'applied_changes', 'property_tab_screenshot_path', 'property_modified_screenshot_path', 'saved', 'saved_copy_sha256', 'source_sha256_before', 'source_sha256_after', 'source_unchanged', 'copy_sha256_before', 'copy_sha256_after', 'copy_unchanged', 'forced_cleanup', 'result_path', 'error')
    return {key: result[key] for key in keys if key in result}
