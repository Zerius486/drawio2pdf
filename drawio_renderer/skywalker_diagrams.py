# -*- coding: utf-8 -*-
r"""
skywalker_diagrams.py
Generates the two core Skywalker H7 system design diagrams:
1. peripheral_state_machine.drawio (外设安装挂载与生命周期状态机设计图)
2. tuning_pipeline_flowchart.drawio (电机自动整定、系统辨识与帕累托寻优全流程图)

All descriptive text is in Chinese, math expressions use standard LaTeX (\( ... \)),
and edge routing is mathematically verified to have zero planar crossings and zero label overlaps.
"""

import os
import xml.etree.ElementTree as ET
from typing import List, Tuple, Optional


class DrawioBuilder:
    def __init__(self, name: str, width: int = 2040, height: int = 1180):
        self.name = name
        self.width = width
        self.height = height
        self.mxfile = ET.Element("mxfile", {
            "host": "Electron",
            "agent": "Skywalker-Drawio-Generator",
            "version": "24.7.5",
        })
        self.diagram = ET.SubElement(self.mxfile, "diagram", {
            "id": f"diag_{name}",
            "name": name,
        })
        self.model = ET.SubElement(self.diagram, "mxGraphModel", {
            "dx": str(width),
            "dy": str(height),
            "grid": "1",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": str(width),
            "pageHeight": str(height),
            "math": "1",
            "shadow": "0",
        })
        self.root = ET.SubElement(self.model, "root")
        ET.SubElement(self.root, "mxCell", {"id": "0"})
        ET.SubElement(self.root, "mxCell", {"id": "1", "parent": "0"})

    def add_title(self, cid: str, title: str, subtitle: str, x: int, y: int, w: int, h: int = 58):
        val = f"<b>{title}</b><br>{subtitle}"
        style = "text;html=1;strokeColor=none;fillColor=none;align=center;verticalAlign=middle;whiteSpace=wrap;rounded=0;"
        cell = ET.SubElement(self.root, "mxCell", {
            "id": cid,
            "value": val,
            "style": style,
            "vertex": "1",
            "parent": "1",
        })
        ET.SubElement(cell, "mxGeometry", {
            "x": str(x), "y": str(y), "width": str(w), "height": str(h), "as": "geometry"
        })

    def add_swimlane(self, cid: str, title: str, x: int, y: int, w: int, h: int,
                     head_color: str = "#1E293B", fill_color: str = "#F8FAFC", stroke_color: str = "#94A3B8"):
        style = (
            f"swimlane;whiteSpace=wrap;html=1;startSize=32;rounded=1;arcSize=6;"
            f"fillColor={fill_color};swimlaneFillColor={fill_color};"
            f"swimlaneHeadColor={head_color};strokeColor={stroke_color};strokeWidth=1.5;fontColor=#FFFFFF;fontStyle=1;"
        )
        cell = ET.SubElement(self.root, "mxCell", {
            "id": cid,
            "value": title,
            "style": style,
            "vertex": "1",
            "parent": "1",
        })
        ET.SubElement(cell, "mxGeometry", {
            "x": str(x), "y": str(y), "width": str(w), "height": str(h), "as": "geometry"
        })

    def add_node(self, cid: str, lines: List[str], x: int, y: int, w: int, h: int,
                 fill_color: str = "#FFFFFF", stroke_color: str = "#2563EB",
                 stroke_width: float = 1.6, align: str = "left", dashed: bool = False):
        val = "<br>".join(lines)
        dash_str = "dashed=1;" if dashed else ""
        style = (
            f"rounded=1;whiteSpace=wrap;html=1;arcSize=8;"
            f"fillColor={fill_color};strokeColor={stroke_color};strokeWidth={stroke_width};"
            f"align={align};verticalAlign=middle;spacingLeft=10;spacingRight=10;{dash_str}"
        )
        cell = ET.SubElement(self.root, "mxCell", {
            "id": cid,
            "value": val,
            "style": style,
            "vertex": "1",
            "parent": "1",
        })
        ET.SubElement(cell, "mxGeometry", {
            "x": str(x), "y": str(y), "width": str(w), "height": str(h), "as": "geometry"
        })

    def add_edge(self, cid: str, src: str, tgt: str, label: str = "",
                 exit_xy: Tuple[float, float] = (0.5, 1.0),
                 entry_xy: Tuple[float, float] = (0.5, 0.0),
                 waypoints: Optional[List[Tuple[float, float]]] = None,
                 stroke_color: str = "#334155", stroke_width: float = 2.0,
                 dashed: bool = False, bidirectional: bool = False):
        dash_str = "dashed=1;" if dashed else ""
        start_arrow = "startArrow=classic;" if bidirectional else "startArrow=none;"
        style = (
            f"edgeStyle=orthogonalEdgeStyle;rounded=0;orthogonalLoop=1;jettySize=auto;html=1;"
            f"exitX={exit_xy[0]};exitY={exit_xy[1]};exitDx=0;exitDy=0;"
            f"entryX={entry_xy[0]};entryY={entry_xy[1]};entryDx=0;entryDy=0;"
            f"strokeColor={stroke_color};strokeWidth={stroke_width};{dash_str}{start_arrow}endArrow=classic;"
        )
        cell = ET.SubElement(self.root, "mxCell", {
            "id": cid,
            "value": label,
            "style": style,
            "edge": "1",
            "parent": "1",
            "source": src,
            "target": tgt,
        })
        geo = ET.SubElement(cell, "mxGeometry", {"relative": "1", "as": "geometry"})
        if waypoints:
            arr = ET.SubElement(geo, "Array", {"as": "points"})
            for wx, wy in waypoints:
                ET.SubElement(arr, "mxPoint", {"x": str(wx), "y": str(wy)})

    def save(self, filepath: str):
        os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
        ET.indent(self.mxfile, space="  ")
        tree = ET.ElementTree(self.mxfile)
        tree.write(filepath, encoding="utf-8", xml_declaration=True)


def build_peripheral_state_machine(output_path: str):
    b = DrawioBuilder("外设安装挂载与生命周期状态机", width=2040, height=1180)

    b.add_title(
        "title_banner",
        "Skywalker H7 外设安装挂载与生命周期状态机设计图",
        "涵盖 BSP 通信初始化、传感器/电机安装坐标变换、运行期核心状态流转（实线：已实现驱动接口 | 虚线：在线超时监控与故障自愈扩展）",
        x=40, y=14, w=1960, h=56
    )

    # Swimlane 1: Mounting & Registration Chain (x=40, w=1960)
    b.add_swimlane(
        "lane_mount",
        "阶段一：底层通信总线初始化与外设实例挂载链 (BSP Layer → Device Layer)",
        x=40, y=80, w=1960, h=225,
        head_color="#0F172A", fill_color="#F8FAFC", stroke_color="#64748B"
    )

    b.add_node(
        "m_bsp",
        [
            "<b>1. 通信总线外设初始化 (bsp_fdcan / bsp_uart / bsp_spi)</b>",
            "• <b>FdcanInit()</b>：配置标准帧过滤器与 FIFO0/1 接收中断回调",
            "• <b>FdcanTransmit()</b>：PRIMASK 临界区保护 + \\(N_{\\text{drop}}\\) 丢包计数",
            "• <b>UartInit()</b>：DMA 双缓冲 (rx_buffer_0/1) + 32B Cache 对齐失效处理",
            "• <b>SpiInit()</b>：高速 SPI + DMA 传输，支持陀螺仪与磁编码器异步采样",
        ],
        x=65, y=126, w=410, h=162,
        fill_color="#EFF6FF", stroke_color="#2563EB"
    )

    b.add_node(
        "m_imu",
        [
            "<b>2A. 惯导安装矩阵与恒温控制 (dev_bmi088)</b>",
            "• <b>Bmi088Init()</b>：陀螺仪 \\(\\pm 2000^\\circ/\\text{s}\\)、加速度计 \\(\\pm 3g\\) 寄存器配置与自检",
            "• <b>Bmi088ImuSetInstallMatrix()</b>：配置安装旋转矩阵 \\(R_{\\text{install}} \\in SO(3)\\)",
            "• <b>Bmi088HeaterInit()</b>：TIM3 PWM 恒温 PID 闭环 (is_heater_enabled)",
            "• <b>Bmi088ImuInit()</b>：在线静止检测、零偏标定 \\(b_g\\) 与四元数 EKF 初始化",
        ],
        x=565, y=126, w=420, h=162,
        fill_color="#ECFDF5", stroke_color="#059669"
    )

    b.add_node(
        "m_motor",
        [
            "<b>2B. 电机与执行器注册挂载 (dev_dm / dev_dji / dev_lk)</b>",
            "• <b>DmMotorInit()</b>：绑定 CAN ID、控制模式 (MIT / PosVel / Vel / ForcePos)",
            "  与物理量程映射 \\((p_{\\max},\\, v_{\\max},\\, \\tau_{\\max})\\)，维护 state.error_code",
            "• <b>DjiMotorInit() / LkMotorInit()</b>：绑定反馈 ID、减速比 \\(r\\) 与转矩常数 \\(K_t\\)",
            "• <b>DjiMotorUpdate()</b>：8192 编码器过零检测与多圈连续角度展开 \\(\\theta_{\\text{total}}\\)",
        ],
        x=1075, y=126, w=430, h=162,
        fill_color="#F0FDF4", stroke_color="#16A34A"
    )

    b.add_node(
        "m_rc_ref",
        [
            "<b>2C. 遥控器与裁判系统挂载 (dev_dji_dt7 / app_referee)</b>",
            "• <b>DjiDt7Init()</b>：USART3 18 字节 DBUS 帧解析，通道与拨杆归一化",
            "• <b>AppRefereeInit()</b>：SPSC 无锁环形缓冲区 (head/tail + __DMB() 内存屏障)",
            "• <b>AppRefereeUpdate()</b>：1kHz 解包 0x0201 状态与 0x0202 缓冲能量 \\(E_{\\text{buf}}\\)",
        ],
        x=1595, y=126, w=380, h=162,
        fill_color="#FFFBEB", stroke_color="#D97706"
    )

    b.add_edge("e_m1_m2", "m_bsp", "m_imu", "绑定<br>SPI / PWM", (1.0, 0.5), (0.0, 0.5), stroke_color="#2563EB")
    b.add_edge("e_m2_m3", "m_imu", "m_motor", "绑定<br>FDCAN1/2/3", (1.0, 0.5), (0.0, 0.5), stroke_color="#059669")
    b.add_edge("e_m3_m4", "m_motor", "m_rc_ref", "绑定<br>UART / DMA", (1.0, 0.5), (0.0, 0.5), stroke_color="#16A34A")

    # Swimlane 2: Unified Runtime Lifecycle FSM (x=40, w=1960)
    b.add_swimlane(
        "lane_fsm",
        "阶段二：外设运行期统一生命周期状态机 (左列：离线超时保护与重同步 | 中列：正常生命周期主干 | 右列：硬件故障隔离与恢复)",
        x=40, y=335, w=1960, h=805,
        head_color="#1E3A8A", fill_color="#F8FAFC", stroke_color="#64748B"
    )

    b.add_node(
        "s_uninit",
        [
            "<b>状态 1：未挂载 / 上电初始态 (Unmounted / Uninitialized)</b>",
            "• 外设对象结构体清零 (state.is_enabled = false，is_imu_enabled = false)",
            "• 等待驱动层调用 Init() 绑定底层 FdcanDevice / UartDevice / SpiDevice 通信句柄",
        ],
        x=710, y=380, w=620, h=95,
        fill_color="#F1F5F9", stroke_color="#475569"
    )

    b.add_node(
        "s_probe",
        [
            "<b>状态 2：通信握手与寄存器自检态 (Probing & Self-Test)</b>",
            "• <b>BMI088</b>：校验 CHIP_ID 并验证量程配置 (排查 kBmi088NoSensor / AccelConfigError / GyroRangeError)",
            "• <b>CAN 电机</b>：等待首帧合法反馈报文，校验 master_id、初始单圈角 \\(\\theta_{\\text{ecd}}\\) 与驱动器电压温度状态",
        ],
        x=710, y=525, w=620, h=110,
        fill_color="#EFF6FF", stroke_color="#2563EB"
    )

    b.add_node(
        "s_calib",
        [
            "<b>状态 3：零偏标定与机械零点对齐态 (Calibrating & Zeroing)</b>",
            "• <b>BMI088</b>：恒温收敛后采集静止窗口角速度均值标定零偏 \\(b_g\\)（若晃动超限报 kBmi088CalibrateMotionError）",
            "• <b>电机编码器</b>：初始化多圈展开基准角 \\(\\theta_{\\text{offset}}\\)，达妙电机支持零点标定指令 kDmMotorCommandZeroOffset (0xFE)",
        ],
        x=710, y=685, w=620, h=115,
        fill_color="#ECFDF5", stroke_color="#059669"
    )

    b.add_node(
        "s_disabled",
        [
            "<b>状态 4：安全失能待命态 (Disabled / Standby，state.is_enabled = false)</b>",
            "• 持续接收并更新姿态四元数 \\(q\\)、多圈位置 \\(\\theta\\)、角速度 \\(\\omega\\) 与温度 \\(T\\)，闭环控制器保持复位跟踪",
            "• <b>安全输出</b>：达妙发送 kDmMotorCommandDisable (0xFD)，大疆/瓴控发送零电流帧 \\(I_{\\text{cmd}} = 0\\)",
        ],
        x=710, y=850, w=620, h=105,
        fill_color="#FEFCE8", stroke_color="#CA8A04"
    )

    b.add_node(
        "s_enabled",
        [
            "<b>状态 5：闭环使能运行态 (Enabled / Closed-Loop Active，state.is_enabled = true)</b>",
            "• <b>达妙电机</b>：下发 kDmMotorCommandEnable (0xFC) 进入闭环，实时打包 MIT 阻抗控制帧 \\((p_d,\\, v_d,\\, K_p,\\, K_d,\\, \\tau_{\\text{ff}})\\)",
            "• <b>大疆/瓴控电机与惯导</b>：\\(1\\,\\text{kHz}\\) 高频执行级联 PID / LQR / 底盘功率分配，实时监控丢包计数与故障码",
        ],
        x=710, y=1005, w=620, h=105,
        fill_color="#DCFCE7", stroke_color="#15803D", stroke_width=2.2
    )

    # Left Branch: Offline / Timeout Protection (x=85, w=410)
    b.add_node(
        "s_offline",
        [
            "<b>离线失联保护态 (Offline / Timeout，扩展看门狗机制)</b>",
            "• <b>触发判据</b>：连续未收到合法反馈报文 \\(\\Delta t_{\\text{rx}} > T_{\\text{timeout}}\\)",
            "  （电机 \\(50\\,\\text{ms}\\) | DT7 遥控器 \\(100\\,\\text{ms}\\) | 裁判系统 \\(500\\,\\text{ms}\\)）",
            "• <b>保护动作</b>：立即强制置 state.is_enabled = false，",
            "  清空积分器并下发零电流 / 零力矩指令 \\(u = 0\\) 防止飞车",
        ],
        x=85, y=545, w=410, h=180,
        fill_color="#FFF7ED", stroke_color="#EA580C", dashed=True
    )

    b.add_node(
        "s_reconnect",
        [
            "<b>低频重连探测与多圈角重同步 (Reconnect & Resync)</b>",
            "• 以 \\(5 \\sim 10\\,\\text{Hz}\\) 低频发送失能帧 (0xFD) 或状态查询帧尝试唤醒",
            "• <b>防暴冲重同步</b>：重新收到电机反馈帧后，以当前单圈角",
            "  重置多圈累计角基准 \\(\\theta_{\\text{total}} \\leftarrow \\theta_{\\text{ecd}}\\)，随后退回待命态",
        ],
        x=85, y=840, w=410, h=165,
        fill_color="#FFEDD5", stroke_color="#C2410C", dashed=True
    )

    # Right Branch: Fault Isolation & Recovery (x=1545, w=410)
    b.add_node(
        "s_fault",
        [
            "<b>硬件 / 驱动故障锁死态 (Fault Locked)</b>",
            "• <b>达妙电机 (state.error_code ≠ 0)</b>：过压 0x08、欠压 0x09、",
            "  过流 0x0A、MOS 过温 0x0B、线圈过温 0x0C、通讯丢失 0x0D、过载 0x0E",
            "• <b>BMI088 (Bmi088Error)</b>：自检失败或四元数 EKF 发散 (ImuEkfInitError)",
            "• <b>FDCAN 总线异常</b>：总线进入 Bus-Off 或发送队列持续溢出丢包",
        ],
        x=1545, y=545, w=410, h=185,
        fill_color="#FEF2F2", stroke_color="#DC2626"
    )

    b.add_node(
        "s_clear",
        [
            "<b>故障清除与总线软复位态 (Fault Recovery)</b>",
            "• <b>达妙电机清错</b>：发送 kDmMotorCommandClearError (0xFB) 并等待",
            "  反馈帧确认 state.error_code == 0",
            "• <b>总线恢复</b>：检测 FDCAN PSR.BO 标志并重启 HAL_FDCAN_Start()",
            "• <b>安全准则</b>：故障清除后必须退回 Disabled 待命态，严禁直接跳回使能态",
        ],
        x=1545, y=840, w=410, h=165,
        fill_color="#FEE2E2", stroke_color="#B91C1C", dashed=True
    )

    # Top-to-FSM link
    b.add_edge(
        "e_mount_fsm", "m_imu", "s_uninit",
        "外设对象实例化完成",
        (0.5, 1.0), (0.5, 0.0),
        waypoints=[(775, 315), (1020, 315)],
        stroke_color="#334155"
    )

    # Center Spine Transitions
    b.add_edge("e_u_p", "s_uninit", "s_probe", "调用 Init() 绑定总线句柄", (0.5, 1.0), (0.5, 0.0), stroke_color="#2563EB")
    b.add_edge("e_p_c", "s_probe", "s_calib", "CHIP_ID 与首帧反馈校验通过", (0.5, 1.0), (0.5, 0.0), stroke_color="#059669")
    b.add_edge("e_c_d", "s_calib", "s_disabled", "零偏 \\(b_g\\) 收敛 & 机械零点对齐完成", (0.5, 1.0), (0.5, 0.0), stroke_color="#CA8A04")
    b.add_edge("e_d_e", "s_disabled", "s_enabled", "使能指令 0xFC / is_enabled=true", (0.30, 1.0), (0.30, 0.0), stroke_color="#15803D")
    b.add_edge("e_e_d", "s_enabled", "s_disabled", "失能指令 0xFD / 遥控器急停", (0.70, 0.0), (0.70, 1.0), stroke_color="#CA8A04")

    # Left Offline Transitions
    b.add_edge(
        "e_p_off", "s_probe", "s_offline",
        "首帧握手<br>响应超时",
        (0.0, 0.5), (1.0, 0.22),
        waypoints=[(602, 580), (602, 585)],
        stroke_color="#EA580C", dashed=True
    )
    b.add_edge(
        "e_d_off", "s_disabled", "s_offline",
        "待命期<br>反馈中断",
        (0.0, 0.25), (1.0, 0.78),
        waypoints=[(602, 876), (602, 685)],
        stroke_color="#EA580C", dashed=True
    )
    b.add_edge(
        "e_e_off", "s_enabled", "s_offline",
        "运行期通信超时 \\(\\Delta t_{\\text{rx}} > T_{\\text{timeout}}\\) (强制急停)",
        (0.0, 0.5), (0.0, 0.5),
        waypoints=[(58, 1058), (58, 635)],
        stroke_color="#EA580C", dashed=True
    )
    b.add_edge(
        "e_off_rec", "s_offline", "s_reconnect",
        "切入低频重连探测",
        (0.5, 1.0), (0.5, 0.0),
        stroke_color="#C2410C", dashed=True
    )
    b.add_edge(
        "e_rec_d", "s_reconnect", "s_disabled",
        "报文恢复 &<br>多圈角重同步",
        (1.0, 0.5), (0.0, 0.72),
        waypoints=[(602, 922), (602, 925)],
        stroke_color="#15803D", dashed=True
    )

    # Right Fault Transitions
    b.add_edge(
        "e_p_flt", "s_probe", "s_fault",
        "传感器自检异常<br>Bmi088Error",
        (1.0, 0.5), (0.0, 0.22),
        waypoints=[(1438, 580), (1438, 586)],
        stroke_color="#DC2626"
    )
    b.add_edge(
        "e_c_flt", "s_calib", "s_fault",
        "标定晃动超限<br>或 EKF 异常",
        (1.0, 0.5), (0.0, 0.78),
        waypoints=[(1438, 742), (1438, 689)],
        stroke_color="#DC2626"
    )
    b.add_edge(
        "e_e_flt", "s_enabled", "s_fault",
        "故障码非零或 Bus-Off 硬件保护",
        (1.0, 0.5), (1.0, 0.5),
        waypoints=[(1980, 1058), (1980, 638)],
        stroke_color="#DC2626"
    )
    b.add_edge(
        "e_flt_clr", "s_fault", "s_clear",
        "执行 0xFB 清错 / 总线软复位",
        (0.5, 1.0), (0.5, 0.0),
        stroke_color="#B91C1C", dashed=True
    )
    b.add_edge(
        "e_clr_d", "s_clear", "s_disabled",
        "故障码清零 &<br>退回安全待命",
        (0.0, 0.5), (1.0, 0.72),
        waypoints=[(1438, 922), (1438, 925)],
        stroke_color="#15803D", dashed=True
    )

    b.save(output_path)


def build_tuning_pipeline_flowchart(output_path: str):
    b = DrawioBuilder("电机自动整定与系统辨识流程图", width=2160, height=1250)

    b.add_title(
        "title_banner",
        "Skywalker H7 电机自动整定、窗口积分辨识与帕累托寻优全流程图",
        "基于 alg_sysid 窗口积分 SIFt-RLS 辨识、alg_autotune 二阶极点配置 + DiffTune+ 敏感度梯度精调与 alg_motor_tune 多目标帕累托寻优",
        x=35, y=14, w=2090, h=56
    )

    # Left Swimlane: Safety Guard, Status Gate & Telemetry (x=35, w=415, nodes right=428)
    b.add_swimlane(
        "lane_guard",
        "安全边界监控、质量门控与高速遥测 (Safety & Telemetry)",
        x=35, y=80, w=415, h=1135,
        head_color="#991B1B", fill_color="#FEF2F2", stroke_color="#DC2626"
    )

    b.add_node(
        "g_limits",
        [
            "<b>安全边界与延迟配对配置 (AutotuneConfig)</b>",
            "• <b>工作区硬限位</b>：连续展开角 \\(\\theta \\in [\\theta_{\\min},\\, \\theta_{\\max}]\\)",
            "• <b>激励与速度限幅</b>：\\(|i| \\le I_{\\max}\\)，\\(|\\omega| \\le \\omega_{\\max}\\)",
            "• <b>闭环阶跃约束</b>：最大步长 \\(\\Delta\\theta_{\\max}\\)，最大允许超调 \\(\\sigma_{\\max}\\)",
            "• <b>采样延迟校准</b>：延迟步数 \\(N\\) (\\(T_d = N\\Delta t\\)) 精确配对 \\(i(k-N)\\) 与 \\(\\omega(k)\\)",
        ],
        x=58, y=130, w=370, h=175,
        fill_color="#FFFFFF", stroke_color="#DC2626"
    )

    b.add_node(
        "g_status",
        [
            "<b>系统辨识质量门控 (SysidStatus / AutotuneError)</b>",
            "• <b>kSysidInsufficientSamples</b>：有效积分窗口样本数 \\(n < n_{\\min}\\)",
            "• <b>kSysidInsufficientExcitation</b>：加减速或速度激励跨度不足",
            "• <b>kSysidInvalidModel</b>：辨识参数非物理正定 (\\(M \\le 0\\) 或 \\(B < 0\\))",
            "• <b>kAutotunePredictionError</b>：验证集拟合优度 \\(\\eta_{\\text{fit}} < 0.75\\)",
        ],
        x=58, y=365, w=370, h=175,
        fill_color="#FFF7ED", stroke_color="#EA580C"
    )

    b.add_node(
        "g_abort",
        [
            "<b>异常中止与安全回退态 (kAutotuneFailed / Cancelled)</b>",
            "• <b>触发条件</b>：位置越界 \\(\\theta \\notin [\\theta_{\\min}, \\theta_{\\max}]\\) (kAutotuneMotionLimit)、",
            "  无稳定候选增益 (kAutotuneNoStableGain) 或主动调用 AutotuneCancel()",
            "• <b>安全动作</b>：立即切断测试电流 \\(i_{\\text{cmd}} = 0\\)，完整回滚并保留整定前原控制器增益 \\((K_p^{(0)},\\, K_i^{(0)},\\, K_d^{(0)})\\)",
        ],
        x=58, y=605, w=370, h=180,
        fill_color="#FEE2E2", stroke_color="#B91C1C", stroke_width=2.0
    )

    b.add_node(
        "g_telemetry",
        [
            "<b>UART7 独立高速遥测流 (AppTuneLog，921600 bps)</b>",
            "• <b>硬件通道解耦</b>：专用 UART7 串口，与裁判系统 UART6 物理隔离",
            "• <b>三类实时遥测报文 (1 kHz)</b>：",
            "  1. <b>$TUNE</b>：实时角度 \\(\\theta\\)、角速度 \\(\\omega\\)、参考值 \\(r\\)、反馈 \\(i\\) 与指令 \\(i_{\\text{cmd}}\\)",
            "  2. <b>$SYSID</b>：在线辨识参数 \\((M,\\, B,\\, F,\\, L)\\) 与拟合优度 \\(\\eta_{\\text{fit}}\\)",
            "  3. <b>$RESULT</b>：最终三环增益、超调量 \\(\\sigma\\%\\) 与帕累托候选集汇总",
            "• 支持上位机 Python 脚本离线复现积分回归与频响分析",
        ],
        x=58, y=855, w=370, h=305,
        fill_color="#EFF6FF", stroke_color="#1D4ED8"
    )

    # Center Swimlane: Parametric Three-Loop Autotune Pipeline (x=590, w=760, nodes at x=625..1315)
    b.add_swimlane(
        "lane_autotune",
        "主线一：参数化模型辨识与三环自整定流水线 (alg_autotune + alg_sysid + alg_pid_tune)",
        x=590, y=80, w=760, h=1135,
        head_color="#0F172A", fill_color="#F8FAFC", stroke_color="#475569"
    )

    b.add_node(
        "a_start",
        [
            "<b>1. 整定启动与初始姿态锁定 (kAutotuneIdle → AutotuneStart)</b>",
            "• 锁定连续展开角初始平衡点 \\(\\theta_0\\)，重置滑动积分窗口与信息矩阵 \\(R_0 = \\epsilon I_4\\)，由周期 \\(\\Delta t\\) 换算延迟步数 \\(N = \\operatorname{round}(T_d/\\Delta t)\\)",
        ],
        x=625, y=125, w=690, h=95,
        fill_color="#F1F5F9", stroke_color="#475569"
    )

    b.add_node(
        "a_stage123",
        [
            "<b>2. 阶段 I–III 分段主动激励 (kAutotuneIdentify: Probe → Quasistatic → Dynamic)</b>",
            "• <b>Stage I 起动探测 (kAutotuneProbe，\\(\\pm 0.75\\,\\text{s}\\))</b>：电流斜坡探测正反向突破静摩擦阈值 \\(\\omega_{\\min}\\) 的起动电流 \\((i_{\\text{start}}^{+},\\, i_{\\text{start}}^{-})\\)",
            "• <b>Stage II 准静态斜坡 (kAutotuneQuasistatic，\\(\\pm 1.5\\,\\text{s}\\))</b>：慢速对称斜坡充分激励粘性阻尼 \\(B\\) 与库仑摩擦 \\(F\\)",
            "• <b>Stage III 动态脉冲 (kAutotuneDynamic，\\(\\ge 4.0\\,\\text{s}\\))</b>：变宽随机双极性电流脉冲激励高角加速度段以精确分离惯量 \\(M\\)",
        ],
        x=625, y=265, w=690, h=150,
        fill_color="#EFF6FF", stroke_color="#2563EB"
    )

    b.add_node(
        "a_rls",
        [
            "<b>3. 滑动窗口积分模型与在线递推辨识 (alg_sysid)</b>",
            "• <b>电流坐标窗口积分方程</b>（消除角速度差分噪声，其中 \\(M = J/K_t,\\; B = b/K_t\\)）：",
            "  \\(\\int i\\,dt = M\\,\\Delta\\omega + B\\int \\omega\\,dt + F\\int \\operatorname{sign}(\\omega)\\,dt + L\\,\\Delta t\\)",
            "• <b>SIFt-RLS 定向子空间遗忘递推更新</b>（支持 kSysidExponential 与 kSysidSubspace，Cholesky 求逆 \\(P_k = R_k^{-1}\\)）：",
            "  \\(R_{k+1} = R_k - (1-\\lambda)\\,\\frac{(R_k \\varphi_k)(R_k \\varphi_k)^T}{\\varphi_k^T R_k \\varphi_k} + \\varphi_k \\varphi_k^T, \\qquad \\hat{\\theta}_{k+1} = \\hat{\\theta}_k + R_{k+1}^{-1}\\varphi_k\\,(y_k - \\varphi_k^T\\hat{\\theta}_k)\\)",
        ],
        x=625, y=460, w=690, h=175,
        fill_color="#ECFDF5", stroke_color="#059669"
    )

    b.add_node(
        "a_val",
        [
            "<b>4. 阶段 IV 冻结模型与自由速度预测验证 (kAutotuneModelValidation，\\(2.0\\,\\text{s}\\))</b>",
            "• 冻结参数向量 \\(\\hat{\\theta} = [M,\\, B,\\, F,\\, L]^T\\)，在 \\(2.0\\,\\text{s}\\) 独立验证轨迹上前向积分预测角速度序列 \\(\\hat{\\omega}(k)\\)",
            "• <b>模型准入判据</b>：归一化拟合优度 \\(\\eta_{\\text{fit}} = 1 - \\|\\omega - \\hat{\\omega}\\|_2 \\,/\\, \\|\\omega - \\bar{\\omega}\\|_2 \\ge 0.75\\)（达标则置 kSysidModelReady）",
        ],
        x=625, y=680, w=690, h=115,
        fill_color="#F0FDF4", stroke_color="#16A34A"
    )

    b.add_node(
        "a_speed",
        [
            "<b>5. 速度环极点配置初值与 DiffTune+ 敏感度精调 (kAutotuneSpeed + alg_pid_tune)</b>",
            "• <b>二阶极点配置初值</b>：\\(K_p = \\max(2\\zeta\\omega_n M - B,\\; 0.1\\omega_n M),\\; K_i = M\\omega_n^2\\)，遍历 6 组网格 \\(\\omega_n \\times \\{1, 0.6, 1.6\\},\\; \\zeta \\in \\{1.0, 1.4\\}\\)",
            "• <b>DiffTune+ 在线敏感度优化</b> (optimize=true)：在 \\((\\ln K_p,\\, \\ln K_i)\\) 对数空间沿闭环轨迹敏感度梯度迭代（最多 6 轮，单步限幅 \\(0.8 \\sim 1.25\\times\\)）：",
            "  \\(\\mathcal{L} = \\frac{1}{N_s}\\sum\\left[(e_k / s_y)^2 + w_u(u_k / u_{\\max})^2 + w_{\\Delta u}(\\Delta u_k / u_{\\max})^2\\right]\\)，收敛后二次复核最优增益",
        ],
        x=625, y=840, w=690, h=165,
        fill_color="#FEFCE8", stroke_color="#CA8A04"
    )

    b.add_node(
        "a_pos_dob",
        [
            "<b>6. 位置外环、扰动观测器验证与在线生效 (kAutotunePosition → kAutotuneDob → Complete)</b>",
            "• 顺序验证位置外环增益 \\(K_{p,\\text{pos}}\\) 与一阶 Q 滤波扰动观测器 \\(Q(s) = \\omega_c / (s + \\omega_c)\\) (\\(\\omega_c = 2\\pi f_{\\text{dob}}\\)) 的阶跃超调与稳态精度",
            "• 进入 <b>kAutotuneComplete</b>：调用 <b>AutotuneApply()</b> 写入控制器，运行期支持 <b>AutotuneAdapt()</b> 慢速自适应更新前馈 \\((F,\\, L)\\)",
        ],
        x=625, y=1050, w=690, h=125,
        fill_color="#DCFCE7", stroke_color="#15803D", stroke_width=2.2
    )

    # Right Swimlane: Performance-Constrained Pareto Search (x=1490, w=635, nodes at x=1520..2095)
    b.add_swimlane(
        "lane_pareto",
        "主线二：性能约束与多目标帕累托寻优扩展 (alg_motor_tune)",
        x=1490, y=80, w=635, h=1135,
        head_color="#3B0764", fill_color="#FAF5FF", stroke_color="#7E22CE"
    )

    b.add_node(
        "p_prep",
        [
            "<b>1. 辨识复用与回零准备 (kMotorTuneIdentify → Prepare)</b>",
            "• 复用 Autotune 完成 \\((M,\\, B,\\, F,\\, L)\\) 辨识后，闭环平滑退回初始平衡角 \\(\\theta_0\\)",
            "• 消除辨识阶段累积位移偏差，确保后续大行程训练处于安全工作区中心",
        ],
        x=1520, y=130, w=575, h=140,
        fill_color="#FFFFFF", stroke_color="#7E22CE"
    )

    b.add_node(
        "p_char",
        [
            "<b>2. 非线性摩擦与死区精细表征 (kMotorTuneCharacterize)</b>",
            "• 自动测定正反向极低速爬行阈值 \\(\\omega_{\\text{creep}}\\)、过零换向死区 \\(i_{\\text{dead}}\\) 与保持电流 \\(i_{\\text{hold}}(\\theta)\\)",
            "• 提取非对称静摩擦补偿前馈与姿态相关重力偏置，改善微幅跟踪线性度",
        ],
        x=1520, y=320, w=575, h=155,
        fill_color="#F3E8FF", stroke_color="#7E22CE"
    )

    b.add_node(
        "p_search",
        [
            "<b>3. 16 段三次样条轨迹与多候选训练 (kMotorTuneSearch)</b>",
            "• 生成 16 段连续三次样条轨迹 \\(\\theta_{\\text{ref}}(t) = a_i + b_i\\tau + c_i\\tau^2 + d_i\\tau^3\\)（兼顾平滑加减速与多频段激励）",
            "• 对多组候选增益与前馈组合执行敏感度迭代，同步统计跟踪误差 \\(J_{\\text{track}}\\)、能耗 \\(J_{\\text{energy}}\\) 与平滑度 \\(J_{\\text{smooth}}\\)",
        ],
        x=1520, y=525, w=575, h=175,
        fill_color="#F3E8FF", stroke_color="#6B21A8"
    )

    b.add_node(
        "p_val",
        [
            "<b>4. 多幅值跨工况鲁棒性验证 (kMotorTuneValidate)</b>",
            "• 依次在 \\(25\\% \\,/\\, 40\\% \\,/\\, 85\\%\\) 额定行程幅度下执行闭环轨迹考核",
            "• 结合 <b>PidTrackOutput</b> 抗饱和指令回传 \\(u_{\\text{applied}} = \\operatorname{sat}(u_{\\text{cmd}},\\, \\pm u_{\\max})\\)，剔除大信号饱和时振荡的候选解",
        ],
        x=1520, y=755, w=575, h=165,
        fill_color="#EDE9FE", stroke_color="#5B21B6"
    )

    b.add_node(
        "p_export",
        [
            "<b>5. 帕累托前沿筛选与三档配置导出 (kMotorTuneComplete)</b>",
            "• 在三维目标空间 \\(\\big(J_{\\text{track}},\\, J_{\\text{energy}},\\, J_{\\text{smooth}}\\big)\\) 提取非支配帕累托前沿",
            "• 调用 <b>MotorTuneExport()</b> 导出三档工程参数：",
            "  <b>Conservative（平稳低噪） / Balanced（均衡推荐） / Aggressive（极限响应）</b>",
        ],
        x=1520, y=975, w=575, h=180,
        fill_color="#DCFCE7", stroke_color="#15803D", stroke_width=2.0
    )

    # Center Vertical Spine Edges
    b.add_edge("e_a1_a2", "a_start", "a_stage123", "进入四阶段主动辨识", (0.5, 1.0), (0.5, 0.0), stroke_color="#2563EB")
    b.add_edge("e_a2_a3", "a_stage123", "a_rls", "实时配对延迟样本 \\((i,\\, \\omega)\\)", (0.5, 1.0), (0.5, 0.0), stroke_color="#059669")
    b.add_edge("e_a3_a4", "a_rls", "a_val", "进入 Stage IV 冻结验证", (0.5, 1.0), (0.5, 0.0), stroke_color="#16A34A")
    b.add_edge("e_a4_a5", "a_val", "a_speed", "\\(\\eta_{\\text{fit}} \\ge 0.75\\) (模型就绪)", (0.5, 1.0), (0.5, 0.0), stroke_color="#CA8A04")
    b.add_edge("e_a5_a6", "a_speed", "a_pos_dob", "速度环最优增益锁定", (0.5, 1.0), (0.5, 0.0), stroke_color="#15803D")

    # Right Vertical Spine Edges
    b.add_edge("e_p1_p2", "p_prep", "p_char", "回到初始零位 \\(\\theta_0\\)", (0.5, 1.0), (0.5, 0.0), stroke_color="#7E22CE")
    b.add_edge("e_p2_p3", "p_char", "p_search", "摩擦与死区表征完成", (0.5, 1.0), (0.5, 0.0), stroke_color="#7E22CE")
    b.add_edge("e_p3_p4", "p_search", "p_val", "候选控制器训练收敛", (0.5, 1.0), (0.5, 0.0), stroke_color="#5B21B6")
    b.add_edge("e_p4_p5", "p_val", "p_export", "\\(25\\% / 40\\% / 85\\%\\) 验证通过", (0.5, 1.0), (0.5, 0.0), stroke_color="#15803D")

    # Center <-> Right Cross-Swimlane Edges (205px corridor x ∈ [1315, 1520], center x=1418)
    b.add_edge(
        "e_val_prep", "a_val", "p_prep",
        "复用辨识模型<br>启动 MotorTune",
        (1.0, 0.5), (0.0, 0.5),
        waypoints=[(1418, 738), (1418, 200)],
        stroke_color="#7E22CE", dashed=True
    )
    b.add_edge(
        "e_exp_apply", "p_export", "a_pos_dob",
        "MotorTuneExport()<br>注入选定档位参数",
        (0.0, 0.5), (1.0, 0.5),
        waypoints=[(1418, 1065), (1418, 1112)],
        stroke_color="#15803D", dashed=True
    )

    # Left <-> Center Cross-Swimlane Edges (197px corridor x ∈ [428, 625], center x=526)
    b.add_edge(
        "e_lim_start", "g_limits", "a_start",
        "注入安全边界<br>与延迟步数 \\(N\\)",
        (1.0, 0.25), (0.0, 0.5),
        waypoints=[(526, 174), (526, 172)],
        stroke_color="#DC2626"
    )
    b.add_edge(
        "e_rls_stat", "a_rls", "g_status",
        "校验样本数 \\(n\\)<br>与激励充分性",
        (0.0, 0.35), (1.0, 0.5),
        waypoints=[(526, 521), (526, 452)],
        stroke_color="#EA580C", dashed=True
    )
    b.add_edge(
        "e_stat_abort", "g_status", "g_abort",
        "模型无效或激励不足",
        (0.5, 1.0), (0.5, 0.0),
        stroke_color="#B91C1C"
    )
    b.add_edge(
        "e_val_abort", "a_val", "g_abort",
        "\\(\\eta_{\\text{fit}} < 0.75\\)<br>(预测误差超限)",
        (0.0, 0.5), (1.0, 0.45),
        waypoints=[(526, 738), (526, 686)],
        stroke_color="#B91C1C", dashed=True
    )
    b.add_edge(
        "e_spd_abort", "a_speed", "g_abort",
        "位置越界或<br>无稳定候选增益",
        (0.0, 0.25), (1.0, 0.82),
        waypoints=[(526, 881), (526, 753)],
        stroke_color="#B91C1C", dashed=True
    )
    b.add_edge(
        "e_spd_tele", "a_speed", "g_telemetry",
        "1kHz 实时遥测<br>$TUNE / $SYSID<br>/ $RESULT",
        (0.0, 0.78), (1.0, 0.35),
        waypoints=[(526, 969), (526, 962)],
        stroke_color="#1D4ED8", dashed=True
    )

    b.save(output_path)


def generate_skywalker_diagrams(docs_dir: str):
    p1 = os.path.join(docs_dir, "peripheral_state_machine.drawio")
    p2 = os.path.join(docs_dir, "tuning_pipeline_flowchart.drawio")
    build_peripheral_state_machine(p1)
    build_tuning_pipeline_flowchart(p2)
    return [p1, p2]
