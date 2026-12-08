---
template: home.html
title: Home
hide:
  - navigation
  - toc
hero:
  title: Tartan*
  tagline: >-
    A large-scale multimodal dataset collected with a handheld rig integrating
    lidar, stereo RGB, mmWave radar, thermal, and event cameras.
  # Paths are relative to docs/. `video` needs both .webm and .mp4.
  # video: videos/hero
  poster: images/hero-mosaic.webp
  buttons:
    # TODO: placeholder; replace with the paper's URL.
    - text: Read the paper
      link: https://arxiv.org/abs/XXXX.XXXXX
      primary: true
    - text: Read the documentation
      link: https://radarml.github.io/tartanstar/dataset
      primary: false

# Each tile shows its `video`, else its `image`, else its `icon`.
gallery:
  - label: Lidar
    icon: material/rotate-3d
    link: https://radarml.github.io/tartanstar/format/sensors/#lidar
  - label: Stereo RGB
    icon: material/camera
    link: https://radarml.github.io/tartanstar/format/sensors/#stereo-rgb
  - label: mmWave Radar
    icon: material/radar
    link: https://radarml.github.io/tartanstar/format/sensors/#mmwave-radar
  - label: Thermal Cameras
    icon: material/thermometer
    link: https://radarml.github.io/tartanstar/format/sensors/#thermal-cameras
  - label: Event Cameras
    icon: material/flash
    link: https://radarml.github.io/tartanstar/format/sensors/#event-cameras
  - label: IMU & GPS
    icon: material/crosshairs-gps
    link: https://radarml.github.io/tartanstar/format/imu/
---
