"""Chinese replay presentation strings; never use these as trajectory keys."""

ARM_LABELS = {
    "arm_shoulder_pan.pos": ("肩部旋转", "°"),
    "arm_shoulder_lift.pos": ("肩部升降", "°"),
    "arm_elbow_flex.pos": ("肘部屈伸", "°"),
    "arm_wrist_flex.pos": ("腕部俯仰", "°"),
    "arm_wrist_roll.pos": ("腕部滚转", "°"),
    "arm_gripper.pos": ("夹爪／兼容槽", "°"),
}
SCENE_LABELS = {
    "base.x": ("底盘 X", "m"),
    "base.y": ("底盘 Y", "m"),
    "base.yaw": ("底盘航向", "rad"),
    "object.x": ("方块 X", "m"),
    "object.y": ("方块 Y", "m"),
    "object.z": ("方块 Z", "m"),
}
VELOCITY_LABELS = {
    "x.vel": ("底盘前后速度", "m/s"),
    "y.vel": ("底盘横移速度", "m/s"),
    "theta.vel": ("底盘转向速度", "°/s"),
}
STATE_LABELS = {**ARM_LABELS, **SCENE_LABELS, **VELOCITY_LABELS}
ACTION_LABELS = {
    **{key: (name + "目标", unit) for key, (name, unit) in ARM_LABELS.items()},
    "x.vel": ("底盘前后指令", "m/s"),
    "y.vel": ("底盘横移指令", "m/s"),
    "theta.vel": ("底盘转向指令", "°/s"),
}
GROUP_IDS = ("arm", "scene", "velocity", "action")
GROUPS = (
    ("关节", tuple(f"{n} {u}" for n, u in ARM_LABELS.values()), 0, 6),
    ("场景", tuple(f"{n} {u}" for n, u in SCENE_LABELS.values()), 6, 12),
    ("实测速度", tuple(f"{n} {u}" for n, u in VELOCITY_LABELS.values()), 12, 15),
    ("控制指令", tuple(f"{n} {u}" for n, u in ACTION_LABELS.values()), 0, 9),
)


def web_groups(state_names, action_names):
    """Associate labels with original column names instead of overriding them."""
    names = (state_names, state_names, state_names, action_names)
    labels = (STATE_LABELS, STATE_LABELS, STATE_LABELS, ACTION_LABELS)
    return [
        {"id": ident, "label": title, "source": "actions" if ident == "action" else "states",
         "series": [
             {"key": source[i], "label": lookup[source[i]][0], "unit": lookup[source[i]][1], "column": i}
             for i in range(low, high)
         ]}
        for ident, (title, _, low, high), source, lookup in zip(GROUP_IDS, GROUPS, names, labels)
    ]
