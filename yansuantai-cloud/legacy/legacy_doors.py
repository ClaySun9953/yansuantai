# -*- coding: utf-8 -*-
"""
旧版八门定位算法，仅作对照，主流程不再引用。

原为 QimenEngine._place_doors_old，内部有两套彼此冲突的取值逻辑
（先按 1-9 数序走，再被 [6, 1, 8, 5, 4, 3, 2, 7] 路径覆盖），
留在引擎里容易被误读为现行规则，故隔离到此。
调用方式：place_doors_old(engine, layout, hour_zhi, xun_shou, is_yang)
"""


def place_doors_old(engine, layout, hour_zhi, xun_shou, is_yang):
    warnings = []

    zhi_list = list(
        "子丑寅卯辰巳午未申酉戌亥"
    )

    if not hour_zhi or hour_zhi not in zhi_list:
        warnings.append(
            "未提供有效时支，八门和值使无法严格定位。"
        )
        hour_index = 0
    else:
        hour_index = zhi_list.index(hour_zhi)

    xun_zhi = (
        xun_shou[1]
        if xun_shou and len(xun_shou) >= 2
        else None
    )

    if xun_zhi not in zhi_list:
        warnings.append(
            "旬首地支无法识别，值使定位存在不确定性。"
        )
        xun_index = 0
    else:
        xun_index = zhi_list.index(xun_zhi)

    # 保留现有项目的门定位方向规则。
    hour_difference = hour_index - xun_index

    # 值使门取旬首遁干地盘落宫对应之门。
    dun_stem = engine.XUN_HEAD_TO_DUN_STEM.get(xun_shou, "戊")
    source_palace = engine.STEM_TO_PALACE.get(dun_stem, 1)
    zhi_shi_door = engine.DOOR_BY_PALACE.get(source_palace, "")
    # 值使落宫：从旬首遁干落宫按时支步数行进，阴遁逆行并经过中宫。
    steps = (hour_index - xun_index) % 12
    if is_yang:
        door_reference = (source_palace - 1 + steps) % 9 + 1
    else:
        door_reference = (source_palace - 1 - steps) % 9 + 1
    dun_stem = engine.XUN_HEAD_TO_DUN_STEM.get(xun_shou, "戊")
    source_palace = engine.STEM_TO_PALACE.get(dun_stem, 1)
    zhi_shi_door = engine.DOOR_BY_PALACE.get(source_palace, "")
    # 阴遁从旬首宫起，按时支相差步数逆行（含中宫）。
    steps = (hour_index - xun_index) % 12
    path = [6, 1, 8, 5, 4, 3, 2, 7]
    start = path.index(source_palace) if source_palace in path else 0
    door_reference = path[(start - steps) % len(path)]

    door_reference = (
        (door_reference - 1) % 9
    ) + 1

    if door_reference == 5:
        door_reference = 2

    # 根据原始九宫门表确定值使门。
    zhi_shi_door = engine.DOOR_BY_PALACE.get(door_reference, "")

    if not zhi_shi_door:
        warnings.append(
            "值使门未能从门表中确定。"
        )
        zhi_shi_door = "休门"

    door_index = engine.DOOR_SEQUENCE.index(
        zhi_shi_door
    )

    for offset in range(8):
        source_index = offset
        source_palace = engine.RING[source_index]

        target_index = (
        engine.RING.index(door_reference if door_reference != 5 else 2)
            + offset
        ) % 8

        target_palace = engine.RING[target_index]

        actual_door_index = (door_index - offset) % 8

        layout[target_palace]["door"] = (
            engine.DOOR_SEQUENCE[actual_door_index]
        )

    layout[5]["door"] = layout[2]["door"]

    return {
        "door_reference_palace": door_reference,
        "zhi_shi_door": zhi_shi_door,
        "warnings": warnings,
    }
