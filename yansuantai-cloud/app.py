import core_engine
import datetime
import math
import random
from datetime import timedelta



import pytz
import streamlit as st

from core_engine import (
    LiuYaoEngine,
    PrecisionSolarEngine,
    QimenEngine,
    TimeAndGeo,
)
from liuren_engine import DaLiuRenEngine
from location_data import (
    CITY_DATA,
    get_city_data,
    validate_coordinates,
)
from ziwei_engine import ZiWeiEngine

st.set_page_config(
    page_title="演算台",
    layout="wide",
    page_icon="🧿",
)


ZHI_NAMES = list("子丑寅卯辰巳午未申酉戌亥")

TZ_CHOICES = {
    "自动": "Asia/Shanghai",
    "新疆": "Asia/Urumqi",
}




def year_to_zhi(year):
    """把出生年份换算成年命地支。"""
    try:
        year = int(year)
    except (TypeError, ValueError):
        return None

    return ZHI_NAMES[(year - 4) % 12]


def get_equation_of_time(dt):
    """NOAA 均时差，返回分钟。"""
    day_of_year = dt.timetuple().tm_yday - 1

    hour = (
        dt.hour
        + dt.minute / 60.0
        + dt.second / 3600.0
    )

    gamma = (
        2.0
        * math.pi
        / 365.24
        * (day_of_year + (hour - 12.0) / 24.0)
    )

    return 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2 * gamma)
        - 0.040849 * math.sin(2 * gamma)
    )


def localize_datetime(timezone_name, naive_dt):
    """将输入时间解释为指定时区的当地民用时间。"""
    timezone = pytz.timezone(timezone_name)

    try:
        return timezone.localize(
            naive_dt,
            is_dst=None,
        )
    except pytz.AmbiguousTimeError as exc:
        raise ValueError(
            "该时间处于夏令时重复时段，无法唯一确定。"
        ) from exc
    except pytz.NonExistentTimeError as exc:
        raise ValueError(
            "该时间在当地不存在，通常由夏令时跳时造成。"
        ) from exc


def to_true_solar_time(
    naive_dt,
    longitude,
    standard_meridian,
    use_equation_of_time=True,
):
    """把当地民用时换算为真太阳时：经度修正 + 均时差。"""
    correction = (
        float(longitude) - float(standard_meridian)
    ) * 4.0

    if use_equation_of_time:
        correction += get_equation_of_time(naive_dt)

    return naive_dt + timedelta(minutes=correction), correction


def get_true_solar_birth(info):
    """按出生地经度与均时差，把出生民用时换算为真太阳时。"""
    naive = datetime.datetime.combine(
        info["birth_date"],
        info["birth_time"],
    )

    aware = localize_datetime(info["birth_timezone"], naive)
    standard_meridian = get_standard_meridian(
        info["birth_timezone"],
        aware,
    )

    corrected, correction = to_true_solar_time(
        naive,
        info["birth_longitude"],
        standard_meridian,
        bool(info.get("calculate_equation_of_time", True)),
    )

    return corrected, correction


def get_year_pillar_by_solar_term(naive_dt):
    """按节气（立春）取年柱与年命地支。"""
    solar = core_engine.PrecisionSolarEngine()
    solar_longitude = solar.get_solar_data(naive_dt)[0]

    pillars = core_engine.TimeAndGeo().get_pillars(
        naive_dt,
        solar_longitude=solar_longitude,
    )

    return pillars["year"], pillars["year"][1]


def get_standard_meridian(timezone_name, local_dt_aware):
    """获取时区标准子午线。"""
    timezone = pytz.timezone(timezone_name)
    offsets = []

    for month in [1, 4, 7, 10]:
        probe = datetime.datetime(
            local_dt_aware.year,
            month,
            1,
            12,
            0,
            0,
        )

        try:
            probe_aware = timezone.localize(
                probe,
                is_dst=False,
            )
        except (
            pytz.AmbiguousTimeError,
            pytz.NonExistentTimeError,
        ):
            continue

        offset = probe_aware.utcoffset()

        if offset is not None:
            offsets.append(
                offset.total_seconds() / 3600.0
            )

    if not offsets:
        current_offset = local_dt_aware.utcoffset()

        if current_offset is None:
            raise ValueError(
                f"无法读取时区 {timezone_name} 的 UTC 偏移。"
            )

        return (
            current_offset.total_seconds() / 3600.0
        ) * 15.0

    return min(
        offsets,
        key=lambda value: abs(value),
    ) * 15.0


def safe_text(value, fallback="未提供"):
    """安全显示空值。"""
    if value is None:
        return fallback

    if isinstance(value, str):
        return value.strip() or fallback

    if isinstance(value, (list, tuple)):
        if not value:
            return fallback

        return "、".join(
            str(item)
            for item in value
        )

    return str(value)


def marker_text(marker):
    """格式化奇门落宫标记。"""
    if not isinstance(marker, dict):
        return "未提供"

    value = safe_text(marker.get("value"))
    palace = safe_text(marker.get("palace_name"))
    status = safe_text(marker.get("status"))

    return (
        f"{value}落{palace}宫"
        f"（{status}）"
    )


def update_shake_time(info):
    """每次点击摇爻都调用此函数。"""
    timezone = pytz.timezone(info["timezone"])
    now_aware = datetime.datetime.now(timezone)
    now_naive = now_aware.replace(tzinfo=None)

    offset = now_aware.utcoffset()

    if offset is None:
        raise ValueError("无法取得本次摇爻时间的 UTC 偏移。")

    line_number = len(
        st.session_state["yao_list"]
    ) + 1

    history = info.get("shake_history", [])

    history.append(
        {
            "line_number": line_number,
            "civil_time": now_aware.strftime(
                "%Y-%m-%d %H:%M:%S %Z"
            ),
        }
    )

    info["last_shake_time"] = history[-1]["civil_time"]
    info["shake_history"] = history

    if len(history) == 1:
        info["local_dt"] = now_naive.isoformat()
        info["local_dt_aware"] = now_aware.isoformat()
        info["utc_offset_hours"] = (
            offset.total_seconds() / 3600.0
        )

    st.session_state["u_info"] = info


def calculate_context(info):
    """计算最终排盘时间、节气、四柱和奇门局数。"""
    local_dt = datetime.datetime.fromisoformat(
        info["local_dt"]
    )

    local_dt_aware = localize_datetime(
        info["timezone"],
        local_dt,
    )

    longitude = float(info["longitude"])
    latitude = float(info["latitude"])
    standard_meridian = float(
        info["standard_meridian"]
    )

    longitude_correction_minutes = (
        longitude - standard_meridian
    ) * 4.0

    local_mean_solar_dt = (
        local_dt
        + timedelta(
            minutes=longitude_correction_minutes
        )
    )

    calculate_eot = bool(
        info.get(
            "calculate_equation_of_time",
            False,
        )
    )

    if calculate_eot:
        equation_of_time_minutes = get_equation_of_time(
            local_dt
        )

        chart_dt = (
            local_mean_solar_dt
            + timedelta(
                minutes=equation_of_time_minutes
            )
        )

        chart_time_label = "均时差修正后的太阳时"
    else:
        equation_of_time_minutes = 0.0
        chart_dt = local_mean_solar_dt
        chart_time_label = "地方平太阳时"

    solar_engine = core_engine.PrecisionSolarEngine()

    (
        solar_longitude,
        term_name,
        dun_type,
        ju_map,
        yue_jiang,
    ) = solar_engine.get_solar_data(chart_dt)

    time_geo = TimeAndGeo()

    pillars = time_geo.get_pillars(
        chart_dt,
        solar_longitude=solar_longitude,
    )

    if term_name not in ju_map:
        raise ValueError(
            f"节气“{term_name}”没有对应奇门局数。"
        )

    ju = ju_map[term_name][
        pillars["yuan_idx"]
    ]

    return {
        "local_dt_aware": local_dt_aware,
        "longitude": longitude,
        "latitude": latitude,
        "standard_meridian": standard_meridian,
        "longitude_correction_minutes": (
            longitude_correction_minutes
        ),
        "local_mean_solar_dt": local_mean_solar_dt,
        "calculate_eot": calculate_eot,
        "equation_of_time_minutes": (
            equation_of_time_minutes
        ),
        "chart_dt": chart_dt,
        "chart_time_label": chart_time_label,
        "solar_longitude": solar_longitude,
        "term_name": term_name,
        "dun_type": dun_type,
        "yue_jiang": yue_jiang,
        "pillars": pillars,
        "ju": ju,
    }


def get_ziwei_data(info):
    """根据出生信息排紫微本命盘（辅助参考）。"""
    ziwei = ZiWeiEngine()

    solar_iso = info.get("birth_solar_dt")

    if solar_iso:
        birth_dt = datetime.datetime.fromisoformat(solar_iso)
        birth_date = birth_dt.date()
        birth_time = birth_dt.time()
    else:
        birth_date = info.get("birth_date")
        birth_time = info.get("birth_time")

    flow_dt = None
    if info.get("local_dt"):
        flow_dt = datetime.datetime.fromisoformat(info["local_dt"])

    return ziwei.run_natal(
        flow_date=flow_dt.date() if flow_dt else None,
        flow_time=flow_dt.time() if flow_dt else None,
        decadal_start_mode=info.get("decadal_start_mode", "五行局起限"),
        decadal_direction_mode=info.get("decadal_direction_mode", "按阴阳男女"),
        birth_date=birth_date,
        birth_time=birth_time,
        birth_place={
            "name": info.get("birth_place_name"),
            "longitude": info.get("birth_longitude"),
            "latitude": info.get("birth_latitude"),
        },
        gender=info.get("birth_gender"),
        timezone=info.get("birth_timezone"),
        leap_month_rule=info.get("leap_month_rule"),
        user_lunar_month=info.get("user_lunar_month"),
        target_year=info.get("target_year"),
    )


st.markdown(
    """
    <style>
    .status-bar {
        padding: 12px;
        background: #111;
        border: 1px dashed #444;
        border-radius: 6px;
        color: #00CC96;
        font-family: monospace;
        line-height: 1.75;
        margin-bottom: 18px;
    }

    .gua-line {
        font-size: 24px;
        font-family: monospace;
        font-weight: bold;
        margin: 5px 0;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

st.title("🧿 演算台")

if "yao_list" not in st.session_state:
    st.session_state["yao_list"] = []

if "u_info" not in st.session_state:
    st.session_state["u_info"] = {}




with st.sidebar:
    st.header("时空信息")

    st.caption(
        "六爻、奇门为主盘；紫微、大六壬为辅助参考。"
    )

    location_mode = st.radio(
        "地点输入方式",
        ["明确选择城市", "精确输入经纬度"],
    )

    location_valid = True
    location_provider = "内置城市数据"
    coordinate_system = "WGS-84"
    address_text = ""

    if location_mode == "明确选择城市":
        selected_city = st.selectbox(
            "选择城市",
            list(CITY_DATA.keys()),
        )

    tz_choice = st.selectbox(
        "地点时区",
        ["自动", "新疆"],
        index=0,
        help=(
            "自动＝按北京时间（UTC+8），全国通用；"
            "新疆＝按新疆时间（UTC+6），只有按新疆时间生活的人才选。"
        ),
    )

    timezone_name = TZ_CHOICES[tz_choice]
    standard_meridian = get_standard_meridian(
        timezone_name,
        datetime.datetime.now(
            pytz.timezone(timezone_name)
        ),
    )

    if location_mode == "明确选择城市":
        city_data = get_city_data(selected_city)

        city_name = selected_city
        longitude = float(city_data["longitude"])
        latitude = float(city_data["latitude"])
        st.info(
            f"城市：{city_name}\n\n"
            f"经度：{longitude:.6f}°\n\n"
            f"纬度：{latitude:.6f}°\n\n"
            f"时区：{timezone_name}"
        )

    else:
        longitude = st.number_input(
            "经度 Longitude",
            min_value=-180.0,
            max_value=180.0,
            value=120.000000,
            format="%.6f",
        )

        latitude = st.number_input(
            "纬度 Latitude",
            min_value=-90.0,
            max_value=90.0,
            value=30.000000,
            format="%.6f",
        )

        city_name = "未提供地址，仅使用手动坐标"
        location_provider = "用户手动输入"
        coordinate_system = "用户未声明坐标系"

        try:
            validate_coordinates(
                longitude,
                latitude,
            )
        except ValueError as exc:
            location_valid = False
            st.error(str(exc))

        st.info(
            f"地点：{city_name}\n\n"
            f"经度：{longitude:.6f}°\n\n"
            f"纬度：{latitude:.6f}°\n\n"
            f"时区：{timezone_name or '未知'}"
        )

    st.caption(
        "采用时区：北京时间（UTC+8）"
        if timezone_name == "Asia/Shanghai"
        else "采用时区：新疆时间（UTC+6）"
    )

    st.divider()

    calculate_eot = True
    zhi_shi_mode = "宫号含中五"

    if timezone_name:
        local_now = datetime.datetime.now(
            pytz.timezone(timezone_name)
        )
    else:
        local_now = datetime.datetime.now(pytz.UTC)

    st.divider()

    city_keys = list(CITY_DATA.keys())

    if location_mode == "明确选择城市" and city_name in city_keys:
        default_birth_city = city_name
    else:
        default_birth_city = city_keys[0]


    initial_date = st.date_input(
        "初始当地民用日期",
        value=local_now.date(),
        min_value=datetime.date(1900, 1, 1),
        max_value=datetime.date(3000, 12, 31),
    )

    initial_time = st.time_input(
        "初始当地民用时间",
        value=local_now.time().replace(
            microsecond=0
        ),
    )

    user_name = st.text_input("求测人")
    question = st.text_input("问事")

    shake_mode = st.radio(
        "起卦方式",
        ["随机（模拟铜钱）", "手动录入（现实摇卦结果）"],
        horizontal=False,
        help=(
            "手动录入：你自己掷三枚铜钱六次，"
            "把每一爻的结果（老阴/少阳/少阴/老阳）录进来。"
        ),
    )

    st.markdown("---")
    st.markdown("### 出生信息（必填）")
    st.caption(
        "出生信息同时用于：奇门年命、紫微本命盘。"
    )

    birth_date_input = st.date_input(
    "出生日期",
    value=datetime.date(2000, 1, 1),
    min_value=datetime.date(1900, 1, 1),
    max_value=datetime.date(3000, 12, 31),
    )

    birth_time_input = st.time_input(
        "出生时间",
        value=datetime.time(12, 0),
    )

    birth_location_mode = st.radio(
        "出生地点输入方式",
        ["选择城市", "手动输入经纬度"],
        horizontal=True,
    )

    if birth_location_mode == "选择城市":
        birth_city = st.selectbox(
            "出生城市",
            city_keys,
            index=city_keys.index(default_birth_city),
        )

        birth_city_data = get_city_data(birth_city)

        birth_place_name = birth_city
        birth_longitude = float(
            birth_city_data["longitude"]
        )
        birth_latitude = float(
            birth_city_data["latitude"]
        )
        st.caption(
            f"{birth_city}：经度 {birth_longitude:.6f}°，"
            f"纬度 {birth_latitude:.6f}°"
        )

    else:
        birth_place_name = st.text_input(
            "出生地名称，可选",
            value="",
            placeholder="例如：黑龙江省某县某乡",
        )

        birth_longitude = st.number_input(
            "出生地经度",
            min_value=-180.0,
            max_value=180.0,
            value=float(longitude),
            format="%.6f",
        )

        birth_latitude = st.number_input(
            "出生地纬度",
            min_value=-90.0,
            max_value=90.0,
            value=float(latitude),
            format="%.6f",
        )

        st.caption(
            "不知道经纬度？打开手机地图，"
            "长按出生地点，即可复制该点经纬度。"
        )

        try:
            validate_coordinates(
                birth_longitude,
                birth_latitude,
            )
        except ValueError as exc:
            st.error(str(exc))

        if not birth_place_name.strip():
            birth_place_name = "手动经纬度地点"

    birth_tz_choice = st.selectbox(
        "出生地时区",
        ["自动", "新疆"],
        index=0,
        key="birth_tz_choice",
        help="自动＝北京时间（UTC+8）；新疆＝新疆时间（UTC+6）。",
    )

    birth_timezone = TZ_CHOICES[birth_tz_choice]

    birth_gender = st.radio(
        "性别",
        ["男", "女"],
        horizontal=True,
    )

    decadal_start_mode = "五行局起限"
    decadal_direction_mode = "按阴阳男女"
    leap_month_rule = "按下月"
    user_lunar_month = None

    target_year = st.number_input(
        "目标流年，可选",
        min_value=1900,
        max_value=3000,
        value=local_now.year,
    )

    try:
        birth_solar_dt, birth_correction = (
            get_true_solar_birth({
                "birth_date": birth_date_input,
                "birth_time": birth_time_input,
                "birth_timezone": birth_timezone,
                "birth_longitude": birth_longitude,
                "calculate_equation_of_time": calculate_eot,
            })
        )
        birth_year_pillar, year_ming = (
            get_year_pillar_by_solar_term(birth_solar_dt)
        )
        year_ming_note = (
            f"出生年柱 {birth_year_pillar}（以立春为界）｜"
            f"真太阳时 {birth_solar_dt:%H:%M}，"
            f"校正 {birth_correction:+.0f} 分 → 年命 {year_ming}"
        )
    except Exception:
        birth_solar_dt = datetime.datetime.combine(
            birth_date_input,
            birth_time_input,
        )
        birth_correction = None
        birth_year_pillar = None
        year_ming = year_to_zhi(
            birth_date_input.year
        )
        year_ming_note = (
            f"未能按出生地换算真太阳时，"
            f"暂按公历年换算年命 {year_ming}"
        )

    st.caption(year_ming_note)

    st.markdown("---")

    submitted = st.button(
        "锁定地点并开始起卦",
        type="primary",
        width="stretch",
    )

    if submitted:
        if not location_valid:
            st.error(
                "地点无效或尚未确认，已阻止排盘。"
            )

        elif not user_name.strip():
            st.warning("请填写求测人。")

        elif not question.strip():
            st.warning("请填写问事。")

        elif not birth_timezone:
            st.error(
                "出生地时区无法识别，请调整出生地坐标，"
                "或改用城市选择。"
            )

        else:
            initial_dt = datetime.datetime.combine(
                initial_date,
                initial_time,
            )

            try:
                initial_aware = localize_datetime(
                    timezone_name,
                    initial_dt,
                )
            except ValueError as exc:
                st.error(str(exc))
                st.stop()

            utc_offset = initial_aware.utcoffset()

            if utc_offset is None:
                st.error("无法取得当地 UTC 偏移。")
                st.stop()

            st.session_state["u_info"] = {
                "name": user_name.strip(),
                "ask": question.strip(),
                "city": city_name,
                "address": address_text,
                "longitude": float(longitude),
                "latitude": float(latitude),
                "timezone": timezone_name,
                "coordinate_system": coordinate_system,
                "location_provider": location_provider,
                "standard_meridian": float(
                    standard_meridian
                ),
                "utc_offset_hours": (
                    utc_offset.total_seconds() / 3600.0
                ),
                "local_dt": initial_dt.isoformat(),
                "local_dt_aware": initial_aware.isoformat(),
                "calculate_equation_of_time": (
                    calculate_eot
                ),
                "zhi_shi_mode": zhi_shi_mode,
                "shake_mode": shake_mode,
                "shake_history": [],
                "last_shake_time": None,
                "year_ming": year_ming,
                "birth_year_pillar": birth_year_pillar,
                "birth_solar_dt": birth_solar_dt.isoformat(),
                "birth_solar_correction": birth_correction,
                "birth_year": birth_date_input.year,
                "birth_date": birth_date_input,
                "birth_time": birth_time_input,
                "birth_place_name": birth_place_name,
                "birth_longitude": birth_longitude,
                "birth_latitude": birth_latitude,
                "birth_timezone": birth_timezone,
                "birth_gender": birth_gender,
                "decadal_start_mode": decadal_start_mode,
                "decadal_direction_mode": decadal_direction_mode,
                "leap_month_rule": leap_month_rule,
                "user_lunar_month": user_lunar_month,
                "target_year": target_year,
            }

            st.session_state["yao_list"] = []

            st.rerun()


if not st.session_state["u_info"]:
    st.info(
        "请在左侧输入地点和问事，然后锁定后开始起卦。"
    )
    st.stop()


info = st.session_state["u_info"]
yao_list = st.session_state["yao_list"]



if len(yao_list) < 6:
    try:
        current_context = calculate_context(info)
    except Exception as exc:
        st.error(f"无法计算当前时间：{exc}")
        st.stop()

    count = len(yao_list)

    manual_mode = (
        info.get("shake_mode") == "手动录入（现实摇卦结果）"
    )

    st.subheader(
        f"六爻起卦：第 {count + 1} 爻"
        + ("（手动录入）" if manual_mode else "（请摇卦）")
    )

    st.caption(
        "以第一次确定爻值的时刻为起卦时间；"
        "之后五次只生成爻值，不再改变四柱。"
    )

    if manual_mode:
        manual_label = st.radio(
            f"第 {count + 1} 爻的结果",
            ["老阴（6）", "少阳（7）", "少阴（8）", "老阳（9）"],
            horizontal=True,
            key=f"manual_line_{count}",
        )
        manual_value = int(manual_label[-2])

    st.info(
        f"当前时间快照："
        f"{current_context['local_dt_aware'].strftime('%Y-%m-%d %H:%M:%S %Z')}\n\n"
        f"当前四柱："
        f"{current_context['pillars']['year']} "
        f"{current_context['pillars']['month']} "
        f"{current_context['pillars']['day']} "
        f"{current_context['pillars']['hour']}\n\n"
        f"当前最终时间："
        f"{current_context['chart_dt'].strftime('%Y-%m-%d %H:%M:%S')}"
        f"（{current_context['chart_time_label']}）"
    )

    if info.get("shake_history"):
        st.caption("已记录摇爻时刻：")

        for record in info["shake_history"]:
            st.write(
                f"第 {record['line_number']} 爻："
                f"{record['civil_time']}"
            )

    st.write("当前卦象，初爻在下：")

    for index in range(count - 1, -1, -1):
        value = yao_list[index]

        line = (
            "■■■■■"
            if value in [7, 9]
            else "■■　■■"
        )

        label_map = {
            6: "老阴",
            7: "少阳",
            8: "少阴",
            9: "老阳",
        }

        color = (
            "#FF4B4B"
            if value in [6, 9]
            else "#E0E0E0"
        )

        st.markdown(
            f"<div class='gua-line' "
            f"style='color:{color}'>"
            f"{line}（{label_map[value]}）"
            f"</div>",
            unsafe_allow_html=True,
        )

    if st.button(
        ("录入此爻" if manual_mode else "摇出此爻")
        + "并刷新排盘时间",
        type="primary",
        width="stretch",
    ):
        try:
            update_shake_time(info)
        except ValueError as exc:
            st.error(str(exc))
            st.stop()

        value = (
            manual_value
            if manual_mode
            else random.choice([6, 7, 7, 7, 8, 8, 8, 9])
        )

        st.session_state["yao_list"].append(value)

        st.rerun()

    st.stop()



info = st.session_state["u_info"]
yao_list = st.session_state["yao_list"]

try:
    context = calculate_context(info)
except Exception as exc:
    st.error(f"无法计算最终排盘时间：{exc}")
    st.stop()

local_dt_aware = context["local_dt_aware"]
longitude = context["longitude"]
latitude = context["latitude"]
standard_meridian = context["standard_meridian"]
longitude_correction_minutes = (
    context["longitude_correction_minutes"]
)
calculate_eot = context["calculate_eot"]
equation_of_time_minutes = (
    context["equation_of_time_minutes"]
)
chart_dt = context["chart_dt"]
chart_time_label = context["chart_time_label"]
solar_longitude = context["solar_longitude"]
term_name = context["term_name"]
dun_type = context["dun_type"]
yue_jiang = context["yue_jiang"]
pillars = context["pillars"]
ju = context["ju"]


qimen = core_engine.QimenEngine()

qimen_data = qimen.run(
    ju=ju,
    is_yang=dun_type == "阳遁",
    xun=pillars["xun"],
    h_gan=pillars["h_gan"],
    h_zhi=pillars["h_zhi"],
    kw=pillars["kw"],
    day_gan=pillars["day_gan"],
    year_gan=pillars["year"][0],
    year_ming=info.get("year_ming"),
    user_mapping={
        "本人": {
            "rule": "日干",
            "requires_confirmation": False,
        },
        "感情对象": {
            "rule": "乙/六合",
            "requires_confirmation": True,
        },
        "工作关系": {
            "rule": "开门",
            "requires_confirmation": True,
        },
    },
    return_details=True,
    zhi_shi_mode=info.get("zhi_shi_mode", "宫号含中五"),
)

qimen_markers = qimen_data["markers"]

liuyao = core_engine.LiuYaoEngine()

gua_data = liuyao.process(
    codes=yao_list,
    month_branch=pillars["month"][-1],
    day_branch=pillars["day_zhi"],
    day_gan=pillars["day_gan"],
    xun_kong=pillars["kw"],
)

ziwei_data = get_ziwei_data(info)

liuren = DaLiuRenEngine()

liuren_data = liuren.run(
    yue_jiang=yue_jiang,
    hour_zhi=pillars["h_zhi"],
    day_gan=pillars["day_gan"],
    day_zhi=pillars["day_zhi"],
    xun_shou=pillars["xun"],
    xun_kong=pillars["kw"],
    year_zhi=pillars["year"][1],
    month_zhi=pillars["month"][1],
    birth_gan_zhi=info.get("birth_year_pillar"),
    gender=info.get("birth_gender"),
    target_year=info.get("target_year"),
    birth_year=info.get("birth_year"),
)



st.success("六爻完成，排盘时间已锁定在起卦时刻（第一次摇爻）。")

eot_text = (
    f"已计算，{equation_of_time_minutes:+.2f} 分钟"
    if calculate_eot
    else "未计算"
)

st.markdown(
    f"""
    <div class="status-bar">
    地点：{info['city']}<br>
    经度：{longitude:.6f}°　纬度：{latitude:.6f}°<br>
    坐标系：{info['coordinate_system']}　数据来源：{info['location_provider']}<br>
    时区：{info['timezone']}　UTC偏移：UTC{info['utc_offset_hours']:+.1f}<br>
    最后摇爻时刻：{safe_text(info.get('last_shake_time'))}<br>
    起卦时刻：{safe_text(str(info.get('local_dt', '')).replace('T', ' '))}（第一次摇爻锁定）<br>
    经度修正：{longitude_correction_minutes:+.2f} 分钟<br>
    均时差：{eot_text}<br>
    最终排盘时间：{chart_dt.strftime('%Y-%m-%d %H:%M:%S')}
    （{chart_time_label}）<br>
    太阳黄经：{solar_longitude:.4f}°　节气：{term_name}
    </div>
    """,
    unsafe_allow_html=True,
)

c1, c2, c3, c4 = st.columns(4)

c1.metric(
    chart_time_label,
    chart_dt.strftime("%m-%d %H:%M:%S"),
    "早子时"
    if pillars["is_early_zi"]
    else None,
)

c2.metric(
    "四柱",
    (
        f"{pillars['year']} "
        f"{pillars['month']} "
        f"{pillars['day']} "
        f"{pillars['hour']}"
    ),
)

c3.metric(
    "奇门",
    f"{dun_type}{ju}局",
    f"值符：{qimen_markers['zhi_fu']['value']}",
)

c4.metric(
    "大六壬",
    safe_text(
        liuren_data["san_chuan_rule"]
    ),
    "辅助参考",
)

st.write(f"### 问测：{info['ask']}")

decadal_info = ziwei_data.get("decadal_limits") or {}
leap_handling = ziwei_data.get("leap_month_handling") or {}
leap_note = ""
if leap_handling.get("is_leap_month"):
    leap_note = (
        f"；出生于闰{leap_handling.get('original_month')}月，"
        f"依《全书》作{leap_handling.get('effective_month')}月推排"
    )

st.markdown(
    f"""
    <div style="border-left:3px solid #555;padding:6px 12px;color:#9aa0a6;font-size:12px;line-height:1.8;margin:6px 0 10px;">
    本盘口径<br>
    时间：{chart_time_label}（经度修正 {longitude_correction_minutes:+.1f} 分、均时差 {equation_of_time_minutes:+.1f} 分），起卦时刻锁定在第一次摇爻{leap_note}<br>
    奇门：转盘；九星沿洛书八宫环整体旋转，值符随时干，天禽随天芮；八神阳顺阴逆；值使按宫号含中五计数；中五寄坤<br>
    紫微：真太阳时排盘；{safe_text(ziwei_data.get("wuxing_ju"))}，起限 {safe_text(str(decadal_info.get("start_age")))} 岁、{safe_text(decadal_info.get("direction"))}、每宫十年；四组十二神<br>
    六壬：月将加时；九宗门取三传
    </div>
    """,
    unsafe_allow_html=True,
)



st.divider()
st.subheader("六爻（主盘）")

st.write(
    f"本卦：**{gua_data['ben']}**　"
    f"变卦：**{gua_data['bian']}**　"
    f"动爻：**{safe_text(gua_data['moves'])}**"
)

st.caption(
    f"卦宫：{safe_text(gua_data['palace'])}　"
    f"世爻：第{safe_text(gua_data['shi_position'])}爻　"
    f"应爻：第{safe_text(gua_data['ying_position'])}爻　"
    f"旬空：{safe_text(gua_data['xun_kong'])}"
)

liuyao_rows = []

for line_data in gua_data["lines"]:
    strength = line_data.get("strength", {})

    if isinstance(strength, dict):
        strength = strength.get("label", "未计算")

    hidden_text = []

    for hidden in line_data.get(
        "hidden_lines",
        [],
    ):
        hidden_text.append(
            f"{hidden.get('relative', '')}"
            f"{hidden.get('najia', '')}"
        )

    liuyao_rows.append(
        {
            "爻位": line_data["name"],
            "爻值": line_data["value"],
            "阴阳": line_data["yin_yang"],
            "动爻": "是" if line_data["moving"] else "否",
            "变后": line_data["changed_yin_yang"],
            "纳甲": line_data["najia"],
            "六亲": line_data["relative"],
            "六神": line_data["six_god"],
            "世应": line_data["role"],
            "旬空": "是" if line_data["void"] else "否",
            "旺衰": strength,
            "伏神": "；".join(hidden_text) or "无",
        }
    )

st.dataframe(
    liuyao_rows,
    width="stretch",
    hide_index=True,
)

if gua_data["warnings"]:
    st.warning("六爻警告")
    for item in gua_data["warnings"]:
        st.write(f"- {item}")



st.divider()
st.subheader("奇门遁甲（主盘）")

st.caption(
    f"流派/方法：{qimen_data['school']} | "
    f"{qimen_data['method']}"
)

st.caption(
    f"值使落宫计数：{qimen_data.get('zhi_shi_mode', '——')}"
)

st.write(
    f"遁法：{qimen_data['yin_yang']}　"
    f"局数：{qimen_data['ju_number']}　"
    f"旬首：{qimen_data['xun_shou']}　"
    f"旬空：{safe_text(qimen_data['void_branches'])}"
)

if info.get("birth_year"):
    st.caption(
        f"年命：出生年柱 {safe_text(info.get('birth_year_pillar'))}，"
        f"年命地支 {safe_text(info.get('year_ming'))}"
    )

marker_labels = [
    ("日干", "day_gan"),
    ("年干", "year_gan"),
    ("年命", "year_ming"),
    ("乙", "yi"),
    ("六合", "liu_he"),
    ("开门", "open_door"),
    ("生门", "life_door"),
    ("值符", "zhi_fu"),
    ("值使", "zhi_shi"),
]

marker_rows = []

for label, key in marker_labels:
    marker = qimen_markers[key]

    marker_rows.append(
        {
            "取用符号": label,
            "对象值": marker["value"],
            "落宫": marker["palace_name"],
            "状态": marker["status"],
        }
    )

st.dataframe(
    marker_rows,
    width="stretch",
    hide_index=True,
)

qimen_rows = []

for palace_name, palace_data in (
    qimen_data["palaces"].items()
):
    qimen_rows.append(
        {
            "宫位": palace_name,
            "宫号": palace_data["palace_number"],
            "地盘干": palace_data["earth_stem"],
            "天盘干": palace_data["heaven_stem"],
            "九星": palace_data["star"],
            "八门": palace_data["door"],
            "八神": palace_data["deity"],
            "空亡": "是" if palace_data["void"] else "否",
        }
    )

st.dataframe(
    qimen_rows,
    width="stretch",
    hide_index=True,
)

st.caption(
    "本次取用规则：本人候选取日干；感情对象候选取乙或六合；"
    "工作关系候选取开门。现实对象必须由用户确认，"
    "不会自动等同于具体人物、城市或关系。"
)

if qimen_data["warnings"]:
    st.warning("奇门警告")
    for item in qimen_data["warnings"]:
        st.write(f"- {item}")



st.divider()
st.subheader("紫微斗数（辅助参考）")

st.caption(
    f"模式：{ziwei_data.get('mode')}　"
    f"状态：{ziwei_data.get('status')}"
)

if info.get("birth_solar_dt"):
    st.caption(
        "出生真太阳时："
        + safe_text(
            str(info.get("birth_solar_dt")).replace("T", " ")[:16]
        )
        + "（校正 %+.0f 分钟）"
        % (info.get("birth_solar_correction") or 0.0)
    )

st.caption(
    "紫微为辅助参考，不单独作结论；本命盘已按出生地真太阳时排盘。"
)

if ziwei_data.get("status") == "invalid":
    st.error(safe_text(ziwei_data.get("warnings")))
else:
    leap_shown = ziwei_data.get("leap_month_handling") or {}
    leap_text = ""
    if leap_shown.get("is_leap_month"):
        leap_text = (
            f"（闰{leap_shown.get('original_month')}月，"
            f"依《全书》作{leap_shown.get('effective_month')}月推排）"
        )

    st.write(
        f"农历：{safe_text(ziwei_data.get('lunar_month'))}月 "
        f"{safe_text(ziwei_data.get('lunar_day'))}日{leap_text}　"
        f"五行局：{safe_text(ziwei_data.get('wuxing_ju'))}"
    )

    ming = safe_text(ziwei_data.get("ming_gong_branch"))
    shen = safe_text(ziwei_data.get("shen_gong_branch"))

    if ming != "未提供" or shen != "未提供":
        st.write(f"命宫：{ming}　身宫：{shen}")

    spouse_palace = ziwei_data.get("spouse_palace")

    if spouse_palace:
        spouse_stars = safe_text(
            spouse_palace.get(
                "all_stars",
                spouse_palace.get("main_stars"),
            ),
            "空宫",
        )

        st.write(
            f"夫妻宫：{spouse_palace.get('branch')}　"
            f"星曜：{spouse_stars}"
        )

    twelve_palaces = ziwei_data.get(
        "twelve_palaces_by_name"
    ) or {}

    if twelve_palaces:
        ziwei_rows = []

        for palace_name, palace_data in twelve_palaces.items():
            stars = palace_data.get(
                "all_stars",
                palace_data.get("main_stars", []),
            )

            gods = palace_data.get("gods") or {}
            gods_text = "　".join(
                gods.get(k, "") for k in ("长生", "博士", "将前", "岁前")
            ).strip()

            ziwei_rows.append(
                {
                    "宫名": palace_name,
                    "地支": palace_data.get("branch"),
                    "星曜": safe_text(stars, "空宫"),
                    "十二神": gods_text,
                    "命宫": (
                        "是"
                        if palace_data.get("is_ming_gong")
                        else ""
                    ),
                    "身宫": (
                        "是"
                        if palace_data.get("is_shen_gong")
                        else ""
                    ),
                }
            )

        st.dataframe(
            ziwei_rows,
            width="stretch",
            hide_index=True,
        )

        st.caption(
            "十二神口径：长生按五行局起（土五局在申），博士起于禄存；"
            "此二组依阴阳男女顺逆。将前按年支三合定将星、岁前以生年支起岁建，"
            "此二组恒顺行。将前十二神不见于《紫微斗数全书》，为后世（王亭之系统）增益。"
        )

        st.caption(
            "本盘未排：解神、天月、天巫、天厨、阴煞。"
            "紫微斗数原典仅存《紫微斗数全书》《紫微斗数全集》《紫微斗数捷览》三种，"
            "其中均无这五颗星的安星法，属后世增补且各家起法不一。"
            "蜚廉、破碎虽有安法但版本互相冲突，故本程序一并从略。"
        )

    four_transformations = ziwei_data.get(
        "four_transformations",
        {},
    ) or {}

    transformation_items = four_transformations.get(
        "items",
        {},
    ) or {}

    if transformation_items:
        transformation_rows = []

        for name, item in transformation_items.items():
            transformation_rows.append(
                {
                    "四化": name,
                    "星曜": item.get("star"),
                    "宫位": item.get("palace_name"),
                    "地支": item.get("branch"),
                    "状态": item.get("status"),
                }
            )

        st.dataframe(
            transformation_rows,
            width="stretch",
            hide_index=True,
        )

    decadal_limits = ziwei_data.get(
        "decadal_limits",
        {},
    ) or {}

    decadal_palaces = decadal_limits.get(
        "palaces",
        [],
    ) or []

    if decadal_palaces:
        st.caption(
            f"大限方向：{safe_text(decadal_limits.get('direction'))}　"
            f"起限：{safe_text(decadal_limits.get('start_age'))}岁"
        )

        decadal_rows = []

        for palace_data in decadal_palaces:
            decadal_rows.append(
                {
                    "宫位": palace_data.get("palace_name"),
                    "地支": palace_data.get("branch"),
                    "起岁": palace_data.get("start_age"),
                    "止岁": palace_data.get("end_age"),
                }
            )

        st.dataframe(
            decadal_rows,
            width="stretch",
            hide_index=True,
        )

    annual_data = ziwei_data.get(
        "annual_data",
        {},
    ) or {}

    liu_stars = annual_data.get("liu_stars") or {}

    if liu_stars:
        st.write(
            "流年流曜："
            + "　".join(f"{k}在{v}" for k, v in liu_stars.items())
        )

    flow = annual_data.get("flow") or {}

    if flow.get("status") == "已计算":
        st.write(
            "流月命宫：" + flow["month_branch"]
            + f"（{flow['month_gan']}月）　"
            + "流日命宫：" + flow["day_branch"]
            + f"（{flow['day_gan']}日）　"
            + "流时命宫：" + flow["hour_branch"]
            + f"（{flow['hour_gan']}时）"
        )

        st.caption(
            "流月流日流时按斗君法：斗君 = 流年支 − 生月支 + 生时支；"
            f"本盘斗君在{flow['dou_jun_branch']}，以求测日期"
            f"{flow['date']}（农历{flow['lunar_month']}月{flow['lunar_day']}日）为准。"
        )

    annual_palace = annual_data.get(
        "annual_palace",
        {},
    ) or {}

    if annual_palace.get("branch"):
        st.write(
            f"流年 {safe_text(annual_data.get('target_year'))}："
            f"命宫在 {annual_palace.get('branch')}　"
            f"（{safe_text(annual_palace.get('palace_name'))}）"
        )

        liu_trans = annual_data.get(
            "transformations",
            {},
        ) or {}

        liu_items = liu_trans.get("items", {}) or {}

        if liu_items:
            liu_rows = []

            for name, item in liu_items.items():
                liu_rows.append(
                    {
                        "流年四化": name,
                        "星曜": item.get("star"),
                        "宫位": item.get("palace_name"),
                        "地支": item.get("branch"),
                        "状态": item.get("status"),
                    }
                )

            st.dataframe(
                liu_rows,
                width="stretch",
                hide_index=True,
            )

if ziwei_data.get("warnings"):
    st.warning("紫微警告")
    for item in ziwei_data["warnings"]:
        st.write(f"- {item}")



st.divider()
st.subheader("大六壬（辅助参考）")

st.caption(
    f"流派/方法：{liuren_data['school']} | "
    f"{liuren_data['method']}"
)

st.warning(
    "大六壬在此程序中仅作辅助参考，不单独作为结论依据。"
)

course_type = liuren_data["course_type"]
three_transmissions = liuren_data[
    "three_transmissions"
]

st.write(
    f"月将：{liuren_data['yue_jiang']}　"
    f"日干寄宫：{liuren_data['day_gan']}寄{liuren_data['ji_gong']}　"
    f"课体：{course_type['name']}　"
    f"三传规则：{three_transmissions['rule']}　"
    f"三传状态：{three_transmissions['status']}"
)

transmission_rows = []

for item in liuren_data["san_chuan"]:
    transmission_rows.append(
        {
            "传位": item["pos"],
            "地支": item["zhi"],
            "天将": item["jiang"],
            "六亲": item["six_relation"],
            "状态": item["status"],
        }
    )

st.dataframe(
    transmission_rows,
    width="stretch",
    hide_index=True,
)

lesson_rows = []

for lesson in liuren_data["four_lessons"]:
    lesson_rows.append(
        {
            "课": lesson["name"],
            "上神": lesson["top"],
            "下神": lesson["bottom"],
            "关系": lesson["relation"],
        }
    )

st.dataframe(
    lesson_rows,
    width="stretch",
    hide_index=True,
)

with st.expander("查看天地盘与三传推导日志"):
    st.write("地盘支 -> 天盘支：")

    st.write(
        "；".join(
            f"{earth}上临{heaven}"
            for earth, heaven in (
                liuren_data[
                    "heaven_plate_by_earth"
                ].items()
            )
        )
    )

    st.write("三传推导：")

    for step in three_transmissions[
        "derivation_steps"
    ]:
        st.write(f"- {step}")

if liuren_data["warnings"]:
    st.warning("大六壬警告")
    for item in liuren_data["warnings"]:
        st.write(f"- {item}")



def _strength_label(line_data):
    strength = line_data.get("strength", {})

    if isinstance(strength, dict):
        return strength.get("label", "未计算")

    return safe_text(strength, "未计算")


def _line_to_text(line_data):
    move = "动" if line_data["moving"] else "静"
    void = "空" if line_data["void"] else ""
    role = line_data["role"] if line_data["role"] != "普通" else ""
    strength = _strength_label(line_data)

    hidden_parts = [
        f"{h.get('relative', '')}{h.get('najia', '')}"
        for h in line_data.get("hidden_lines", [])
    ]
    hidden_text = f" 伏{'/'.join(hidden_parts)}" if hidden_parts else ""

    tail = " ".join(
        part for part in (f"{role}{void}", strength,
                          f"变{line_data['changed_yin_yang']}{hidden_text}") if part.strip()
    )

    return (
        f"{line_data['name']} {line_data['yin_yang']}{move} "
        f"{line_data['najia']} {line_data['six_god']} {line_data['relative']} "
        f"{tail}"
    )


tz_label = (
    "北京时间（UTC+8）"
    if info["timezone"] == "Asia/Shanghai"
    else "新疆时间（UTC+6）"
)

cast_mode = (
    "随机模拟铜钱六次"
    if info.get("shake_mode", "").startswith("随机")
    else "现实摇卦，用户手动录入六爻结果"
)

birth_text = (
    str(info.get("birth_date")) + " " + str(info.get("birth_time"))
    if info.get("birth_date")
    else "未提供"
)
birth_solar_text = (
    str(info.get("birth_solar_dt", "")).replace("T", " ")[:16]
    if info.get("birth_solar_dt")
    else "未计算"
)

prompt_lines = []
prompt_lines.append("以下为程序算定的排盘参数，按盘面直接解读，不要重新推算。")
prompt_lines.append("")
prompt_lines.append("标签含义：[事实] 客观数据／[判定] 程序按规则推出／[缺项] 本程序未排或未算，不得据此断言不存在")
prompt_lines.append("")

_ids = {"B": 0, "L": 0, "Q": 0, "Z": 0, "R": 0}


def tag(prefix):
    _ids[prefix] += 1
    return "[%s%d]" % (prefix, _ids[prefix])


prompt_lines.append("【一、基本信息】")
prompt_lines.append(f"{tag('B')} 求测人／问事　{info['name']}／{info['ask']}　[事实]")
prompt_lines.append(f"{tag('B')} 起卦方式　{cast_mode}　[事实]")
prompt_lines.append(
    f"{tag('B')} 地点／时区　{info['city']} "
    f"{longitude:.4f}°E {latitude:.4f}°N／{tz_label}　[事实]"
)
prompt_lines.append(
    f"{tag('B')} 排盘时间　{chart_dt.strftime('%Y-%m-%d %H:%M:%S')}"
    f"（真太阳时；经度修正 {longitude_correction_minutes:+.2f} 分、"
    f"均时差 {equation_of_time_minutes:+.2f} 分）　[事实]"
)
prompt_lines.append(
    f"{tag('B')} 四柱　{pillars['year']} {pillars['month']} "
    f"{pillars['day']} {pillars['hour']}　[事实]"
)
prompt_lines.append(
    f"{tag('B')} 节气／月建　{term_name}／{pillars['month'][-1]}"
    f"（太阳黄经 {solar_longitude:.2f}°）　[事实]"
)
prompt_lines.append(
    f"{tag('B')} 旬首／旬空　{safe_text(pillars['xun'])}／"
    f"{safe_text(pillars['kw'])}　[事实]"
)
prompt_lines.append(
    f"{tag('B')} 出生／年命　{birth_text}／出生真太阳时 {birth_solar_text}／"
    f"年柱 {safe_text(str(info.get('birth_year_pillar')))}／"
    f"年命 {safe_text(info.get('year_ming'))}／性别 {safe_text(info.get('birth_gender'))}　[事实]"
)
prompt_lines.append(f"{tag('B')} 目标流年　{safe_text(info.get('target_year'))}　[事实]")
prompt_lines.append(
    f"{tag('B')} 本命／行年　"
    f"{safe_text((liuren_data.get('nian_ming') or {}).get('ben_ming'))}／"
    f"{safe_text((liuren_data.get('nian_ming') or {}).get('xing_nian'))}"
    f"（虚岁 {(liuren_data.get('nian_ming') or {}).get('xu_sui')}）　[判定：年柱支与流年虚岁]"
)
prompt_lines.append("")

prompt_lines.append("【二、主盘一：六爻】")
prompt_lines.append(
    f"{tag('L')} 本卦／变卦　{gua_data['ben']} → {gua_data['bian']}　[判定：六爻值定卦]"
)
prompt_lines.append(f"{tag('L')} 动爻　{safe_text(gua_data['moves'])}　[事实]")
prompt_lines.append(
    f"{tag('L')} 世应　世第{safe_text(gua_data['shi_position'])}爻／"
    f"应第{safe_text(gua_data['ying_position'])}爻　[判定：八宫卦变]"
)
prompt_lines.append(
    f"{tag('L')} 卦宫／旬空　{safe_text(gua_data['palace'])}／"
    f"{safe_text(gua_data['xun_kong'])}　[判定]"
)
prompt_lines.append(
    f"{tag('L')} 月建／日辰／日干　{pillars['month'][-1]}／"
    f"{pillars['day_zhi']}／{pillars['day_gan']}　[事实]"
)
for line_data in reversed(gua_data["lines"]):
    prompt_lines.append(f"{tag('L')} {_line_to_text(line_data)}　[事实]")
prompt_lines.append("")

prompt_lines.append("【三、主盘二：奇门遁甲】")
prompt_lines.append(
    f"{tag('Q')} 遁局　{qimen_data['yin_yang']}{qimen_data['ju_number']}局　[判定：拆补法定局]"
)
prompt_lines.append(
    f"{tag('Q')} 旬首／旬空　{safe_text(qimen_data['xun_shou'])}／"
    f"{safe_text(qimen_data['void_branches'])}　[事实]"
)
prompt_lines.append(
    f"{tag('Q')} 值符／值使　{qimen_markers['zhi_fu']['value']} 落"
    f"{qimen_markers['zhi_fu']['palace_name']}宫／{qimen_markers['zhi_shi']['value']} 落"
    f"{qimen_markers['zhi_shi']['palace_name']}宫　[判定]"
)
marker_parts = []
for label, key in marker_labels:
    marker = qimen_markers[key]
    marker_value = safe_text(marker.get("value"), "未取")
    marker_label = label if marker_value == label else f"{label}{marker_value}"
    marker_parts.append(
        f"{marker_label}→{safe_text(marker.get('palace_name'), '未落宫')}"
    )
prompt_lines.append(f"{tag('Q')} 取用　{'；'.join(marker_parts)}　[判定]")

PALACE_ELEMENT = {1: "水", 2: "土", 3: "木", 4: "木", 5: "土", 6: "金", 7: "金", 8: "土", 9: "火"}

for palace_name, palace_data in qimen_data["palaces"].items():
    number = palace_data["palace_number"]
    prompt_lines.append(
        f"{tag('Q')} {palace_name}宫（{number}）　{PALACE_ELEMENT.get(number, '')}　"
        f"{palace_data['deity']}／{palace_data['star']}／{palace_data['door']}／"
        f"天盘{palace_data['heaven_stem']}／地盘{palace_data['earth_stem']}／"
        f"{'空' if palace_data['void'] else '不空'}　[事实]"
    )
prompt_lines.append("")

prompt_lines.append("【四、辅助三：紫微斗数】")
leap_shown = ziwei_data.get("leap_month_handling") or {}
leap_note = ""
if leap_shown.get("is_leap_month"):
    leap_note = (
        f"（闰{leap_shown.get('original_month')}月，依《全书》作"
        f"{leap_shown.get('effective_month')}月）"
    )
prompt_lines.append(
    f"{tag('Z')} 农历　{safe_text(ziwei_data.get('lunar_month'))}月"
    f"{safe_text(ziwei_data.get('lunar_day'))}日{leap_note}　[事实]"
)
prompt_lines.append(
    f"{tag('Z')} 五行局／命身宫　{safe_text(ziwei_data.get('wuxing_ju'))}／"
    f"命{safe_text(ziwei_data.get('ming_gong_branch'))}"
    f"身{safe_text(ziwei_data.get('shen_gong_branch'))}　[判定：命宫纳音]"
)

decadal = ziwei_data.get("decadal_limits") or {}
prompt_lines.append(
    f"{tag('Z')} 大限　{safe_text(decadal.get('direction'))}／"
    f"{safe_text(str(decadal.get('start_age')))} 岁起／每宫十年　[判定：五行局起限]"
)
limit_parts = [
    f"第{i}限{limit.get('palace_name')}{limit.get('start_age')}-{limit.get('end_age')}"
    for i, limit in enumerate(decadal.get("palaces") or [], start=1)
]
if limit_parts:
    prompt_lines.append(f"{tag('Z')} 十二限　{'；'.join(limit_parts)}　[判定]")

for palace_name, palace_data in (ziwei_data.get("twelve_palaces_by_name") or {}).items():
    gods = palace_data.get("gods") or {}
    god_text = "　".join(gods.get(k, "") for k in ("长生", "博士", "将前", "岁前")).strip()
    prompt_lines.append(
        f"{tag('Z')} {palace_name}（{palace_data.get('branch')}）　"
        f"{safe_text(palace_data.get('all_stars', palace_data.get('main_stars', [])), '空宫')}"
        f"／{god_text}　[事实]"
    )

trans = (ziwei_data.get("four_transformations") or {}).get("items") or {}
if trans:
    prompt_lines.append(
        f"{tag('Z')} 生年四化　"
        + "；".join(
            f"{name}化{item.get('star')}在{item.get('palace_name')}"
            for name, item in trans.items()
        )
        + "　[判定]"
    )

annual = ziwei_data.get("annual_data") or {}
if (annual.get("annual_palace") or {}).get("branch"):
    prompt_lines.append(
        f"{tag('Z')} 流年 {safe_text(annual.get('target_year'))}　"
        f"命宫在{annual['annual_palace']['branch']}　[判定]"
    )
if annual.get("liu_stars"):
    prompt_lines.append(
        f"{tag('Z')} 流年流曜　"
        + "　".join(f"{k}在{v}" for k, v in annual["liu_stars"].items())
        + "　[判定]"
    )
flow = annual.get("flow") or {}
if flow.get("status") == "已计算":
    prompt_lines.append(
        f"{tag('Z')} 流月流日流时　流月{flow['month_branch']}（{flow['month_gan']}）／"
        f"流日{flow['day_branch']}（{flow['day_gan']}）／"
        f"流时{flow['hour_branch']}（{flow['hour_gan']}）　[判定：斗君法]"
    )
prompt_lines.append(
    f"{tag('Z')} 未安星曜　解神、天月、天巫、天厨、阴煞、蜚廉、破碎　[缺项：原典三部无安法]"
)
prompt_lines.append("")

prompt_lines.append("【五、辅助四：大六壬】")
gen = liuren_data.get("generals") or {}
prompt_lines.append(
    f"{tag('R')} 月将／占时　{liuren_data['yue_jiang']}／{liuren_data['hour_zhi']}　[事实]"
)
prompt_lines.append(
    f"{tag('R')} 日干支／寄宫　{liuren_data['day_gan']}{liuren_data['day_zhi']}／"
    f"{liuren_data['day_gan']}寄{liuren_data['ji_gong']}　[事实]"
)
prompt_lines.append(
    f"{tag('R')} 旬首／旬空　{safe_text(liuren_data.get('xun_shou'))}／"
    f"{safe_text(liuren_data.get('void_branches'))}　[事实]"
)
prompt_lines.append(
    f"{tag('R')} 贵人　{'昼贵' if liuren_data.get('is_daytime') else '夜贵'}，"
    f"天盘{safe_text(gen.get('gui_ren_start'))}临地盘{safe_text(gen.get('gui_ren_earth'))}，"
    f"{'顺行' if gen.get('forward') else '逆行'}　[判定：贵人落宫方位]"
)
prompt_lines.append(
    f"{tag('R')} 课体　{liuren_data['course_type']['name']}"
    f"（{safe_text(liuren_data['course_type'].get('note'))}）　[判定：九宗门]"
)
prompt_lines.append(
    f"{tag('R')} 天地盘　"
    + "　".join(
        f"{e}上{h}" for e, h in liuren_data["heaven_plate_by_earth"].items()
    )
    + "　[事实]"
)
six_by_heaven = (liuren_data.get("six_relations") or {}).get("by_heaven_branch", {})
for lesson in liuren_data["four_lessons"]:
    prompt_lines.append(
        f"{tag('R')} {lesson['name']}　{lesson['bottom']}上{lesson['top']}／"
        f"{safe_text(lesson.get('relation'))}／"
        f"{safe_text((gen.get('by_heaven_branch') or {}).get(lesson['top']))}／"
        f"{safe_text((six_by_heaven.get(lesson['top']) or {}).get('relation'))}　[判定]"
    )
for item in liuren_data["san_chuan"]:
    prompt_lines.append(
        f"{tag('R')} {item['pos']}　{item['zhi']}／遁干{safe_text(item.get('dun'), '空')}／"
        f"{safe_text(item.get('jiang'))}／{safe_text(item.get('six_relation'))}／"
        f"{safe_text(item.get('wang_shuai'))}／{safe_text(item.get('chang_sheng'))}／"
        f"{'空' if item.get('void') else '不空'}／"
        f"{'、'.join(item.get('shen_sha') or []) or '无'}　[判定]"
    )
sha = (liuren_data.get("shen_sha") or {}).get("by_branch") or {}
if sha:
    prompt_lines.append(
        f"{tag('R')} 神煞　" + "，".join(f"{k}{v}" for k, v in sha.items()) + "　[判定]"
    )
nm = liuren_data.get("nian_ming") or {}
if nm:
    prompt_lines.append(
        f"{tag('R')} 本命／行年上神　"
        f"{safe_text(nm.get('ben_ming'))}上{safe_text(nm.get('ben_ming_shang_shen'))}／"
        f"{safe_text(nm.get('xing_nian'))}上{safe_text(nm.get('xing_nian_shang_shen'))}　[判定]"
    )
prompt_lines.append(
    f"{tag('R')} 未排神煞　月德、天德　[缺项：起法有歧]"
)
prompt_lines.append("")

prompt_lines.append("【解读要求】")
prompt_lines.append("1. 盘面已由程序算定，只解读不重排：不得重新起卦、改宫、改爻、改三传。")
prompt_lines.append("2. 先定用神：据问事判断取哪一爻、哪一宫哪一门，并在依据中写明。")
prompt_lines.append(
    "3. 每条结论必须挂编号依据（如“依据：L3 世六应三”）；"
    "引用[判定]写“程序判定为…”；无编号依据的判断不写。"
)
prompt_lines.append("4. 主次固定：六爻、奇门为主，紫微、六壬仅旁证；冲突以主盘为准，一句说明差异。")
prompt_lines.append("5. 应期给范围（结合冲合、值使、流月），不写“未来某时”。")
prompt_lines.append("6. 盘面不足就直说不足；不编造日期、地点、人物、疾病。")
prompt_lines.append("7. 标[缺项]的为本程序未排，不得据此断言“无此星”“无此煞”。")
prompt_lines.append("")

prompt_lines.append("【输出格式】")
prompt_lines.append("【六爻】结论一句话")
prompt_lines.append("　依据：编号＋盘面内容，2–3 条")
prompt_lines.append("【奇门】结论一句话")
prompt_lines.append("　依据：编号＋盘面内容，2–3 条")
prompt_lines.append("【旁证】紫微：一句；六壬：一句")
prompt_lines.append("【综合】定论、应期、建议 2–3 条")

ai_prompt = "\n".join(prompt_lines)



st.divider()

st.text_area(
    "发送给 AI 的结构化排盘摘要",
    ai_prompt,
    height=760,
)

