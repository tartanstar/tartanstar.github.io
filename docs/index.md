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
  poster: images/hero-mosaic-placeholder.webp
  buttons:
    - text: Explore the dataset
      link: https://radarml.github.io/tartanstar/dataset/
      primary: true
    - text: Tartan* SDK
      link: https://radarml.github.io/tartanstar/sdk/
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

## Get Started

<div class="grid cards" markdown>

- :material-database: **[Dataset](https://radarml.github.io/tartanstar/dataset/)**

    Sensors, recording setup, and the processed [data format](https://radarml.github.io/tartanstar/format/).

- :material-console: **[Tartan* SDK](https://radarml.github.io/tartanstar/sdk/)**

    Load traces, apply transforms, and visualize data with the CLI and [Rerun viewer](https://radarml.github.io/tartanstar/cli/rerun/).

- :material-harddisk: **[Data Processing](https://radarml.github.io/tartanstar/raw/)**

    How raw recordings are [extracted](https://radarml.github.io/tartanstar/extract/cli/) and [processed](https://radarml.github.io/tartanstar/processing/) into the dataset.

</div>
