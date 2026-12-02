"""Study 001 bringup: robot_state_publisher, ros2_control_node, two controllers.

Launch arguments:
  hardware     mock (stock mock_components/GenericSystem) or probe (timing probe); default mock
  output_dir   probe output directory; empty = probe runs without recording
  delay_us     probe busy-wait delay in microseconds (default 0)
  delay_stage  read or write (default read)
"""

from pathlib import Path

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

PLUGINS = {
    "mock": "mock_components/GenericSystem",
    "probe": "timing_probe_hardware/TimingProbeSystem",
}


def _robot_description(share, context):
    hardware = LaunchConfiguration("hardware").perform(context)
    if hardware not in PLUGINS:
        raise RuntimeError(f"hardware must be one of {sorted(PLUGINS)}, got '{hardware}'")
    params = ""
    if hardware == "probe":
        values = {k: LaunchConfiguration(k).perform(context) for k in ("output_dir", "delay_us", "delay_stage")}
        params = "".join(f'<param name="{k}">{v}</param>' for k, v in values.items() if v != "")
    urdf = (share / "urdf" / "one_joint.urdf").read_text()
    return urdf.replace("@HARDWARE_PLUGIN@", PLUGINS[hardware]).replace("@HARDWARE_PARAMS@", params)


def _nodes(context):
    share = Path(get_package_share_directory("study001_bringup"))
    controllers = str(share / "config" / "controllers.yaml")
    return [
        Node(
            package="robot_state_publisher",
            executable="robot_state_publisher",
            parameters=[{"robot_description": _robot_description(share, context)}],
            output="both",
        ),
        # The controller manager receives the robot description on /robot_description and
        # passes its own parameter file to the controllers it loads.
        Node(
            package="controller_manager",
            executable="ros2_control_node",
            parameters=[controllers],
            output="both",
        ),
        Node(package="controller_manager", executable="spawner",
             arguments=["joint_state_broadcaster"], output="both"),
        Node(package="controller_manager", executable="spawner",
             arguments=["position_controller"], output="both"),
    ]


def generate_launch_description():
    return LaunchDescription(
        [
            DeclareLaunchArgument("hardware", default_value="mock", description="mock or probe"),
            DeclareLaunchArgument("output_dir", default_value="", description="probe output directory"),
            DeclareLaunchArgument("delay_us", default_value="0", description="probe busy-wait (µs)"),
            DeclareLaunchArgument("delay_stage", default_value="read", description="read or write"),
            OpaqueFunction(function=_nodes),
        ]
    )
