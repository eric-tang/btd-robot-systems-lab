cmake_minimum_required(VERSION 3.16)
project(study001_bringup NONE)

find_package(ament_cmake REQUIRED)

install(DIRECTORY urdf config launch DESTINATION share/${PROJECT_NAME})

ament_package()
