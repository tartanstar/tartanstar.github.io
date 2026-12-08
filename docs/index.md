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

# Sections, in order. Each `type` is rendered by
# overrides/partials/home/<type>.html; `id`, `title` and `lead` are optional.
# A `content` section places the Markdown body below (else it goes last).
sections:
  # Sensors on the rig; see overrides/partials/home/sensors.html. The
  # examples are from assets/scripts/sensor_examples.py (the paper's hero
  # scenes, in `scenes` order), and the IMU plot from
  # assets/scripts/imu_trace.py.
  - type: sensors
    id: sensors
    title: Explore the sensors
    lead: >-
      Tartan* combines conventional sensors (Stereo RGB and 128-beam lidar) with underexplored sensing modalities, including mmWave radar with raw time signals and a continuous-chirp modulation, high-resolution stereo thermal cameras, and high resolution, high event-rate stereo event cameras. We also provide rich pseudo-labels (stereo depth, panoptic segmentation, human pose), baseline trajectories (up to 4.8km in length) from a state-of-the-art lidar-visual-inertial SLAM system, and terrestrial laser scans for select sequences.
    # Ring and badge geometry is in a 1000 x 1000 frame over the photo:
    # `circles` ([x, y, r] each) or `rect` ([x, y, width, height]) outline
    # each sensor, and `badge` ([x, y]) is its number.
    photo: images/rig.webp
    alt: The Tartan* sensor head, held in both hands
    default: thermal
    scenes: [Construction site, Night path, Forest, Lobby]
    sensors:
      - id: lidar
        name: Lidar
        color: teal-thread
        on: white
        circles: [[530, 771, 129]]
        badge: [530, 616]
        model: Ouster OSDome-128
        link: https://ouster.com/products/hardware/osdome-lidar-sensor
        specs:
          - { k: Rate, v: 10 Hz }
          - { k: Beams, v: 128 × 2048 shots/rotation }
          - { k: Field of view, v: 180° dome }
        docs: https://radarml.github.io/tartanstar/format/sensors/#lidar
        examples: [images/sensors/lidar-1.webp, images/sensors/lidar-2.webp,
          images/sensors/lidar-3.webp, images/sensors/lidar-4.webp]
      - id: rgb
        name: Stereo RGB
        color: gold-thread
        on: black
        circles: [[334, 466, 34], [721, 464, 34]]
        badge: [270, 466]
        model: Stereolabs ZED X
        link: https://www.stereolabs.com/store/products/zed-x-stereo-camera
        specs:
          - { k: Rate, v: 30 Hz }
          - { k: Resolution, v: 1920 × 1200 }
          - { k: Field of view, v: 110° horizontal }
        docs: https://radarml.github.io/tartanstar/format/sensors/#stereo-rgb
        examples: [images/sensors/rgb-1.webp, images/sensors/rgb-2.webp,
          images/sensors/rgb-3.webp, images/sensors/rgb-4.webp]
      - id: radar
        name: mmWave Radar
        color: sky-blue
        on: white
        rect: [328, 302, 402, 104]
        badge: [529, 354]
        model: TI AWR1843AOPEVM
        link: https://www.ti.com/tool/AWR1843AOPEVM
        specs:
          - { k: Chirp rate, v: "1600 Hz, 3 TX × 4 RX" }
          - { k: Range resolution, v: "4 cm, up to 20 m" }
          - { k: Stored as, v: Raw time signals (16-bit I/Q) }
        docs: https://radarml.github.io/tartanstar/format/sensors/#mmwave-radar
        examples: [images/sensors/radar-1.webp, images/sensors/radar-2.webp,
          images/sensors/radar-3.webp, images/sensors/radar-4.webp]
      - id: thermal
        name: Thermal Cameras
        color: scots-rose
        on: white
        circles: [[336, 572, 40], [726, 569, 40]]
        badge: [270, 572]
        model: 2× FLIR Boson+ 640
        link: https://oem.flir.com/products/boson
        specs:
          - { k: Rate, v: 30 Hz }
          - { k: Resolution, v: 640 × 512 }
          - { k: Field of view, v: 95° horizontal }
        docs: https://radarml.github.io/tartanstar/format/sensors/#thermal-cameras
        examples: [images/sensors/thermal-1.webp, images/sensors/thermal-2.webp,
          images/sensors/thermal-3.webp, images/sensors/thermal-4.webp]
      - id: event
        name: Event Cameras
        color: green-thread
        on: white
        circles: [[337, 696, 74], [725, 696, 74]]
        badge: [270, 767]
        model: 2× Prophesee EVK4-HD
        link: https://www.prophesee.ai/event-camera-evk4/
        specs:
          - { k: Event rate, v: 24 Mev/s }
          - { k: Resolution, v: 1280 × 720 }
          - { k: Field of view, v: 76° horizontal }
        docs: https://radarml.github.io/tartanstar/format/sensors/#event-cameras
        examples: [images/sensors/event-1.webp, images/sensors/event-2.webp,
          images/sensors/event-3.webp, images/sensors/event-4.webp]
      - id: imu
        name: IMU
        color: blue-thread
        on: white
        # The IMU is inside the head, so it has no outline or badge.
        model: MicroStrain 3DM-GQ7
        link: https://files.microstrain.com/GQ7+User+Manual/Home.htm
        specs:
          - { k: Rate, v: 100 Hz }
        docs: https://radarml.github.io/tartanstar/format/imu/#gq7-imu
        plot: partials/home/imu-trace.svg
      # Pseudo-labels of the left RGB camera, marked by letter, at the same
      # moments as the sensor examples. The examples are from
      # assets/scripts/label_examples.py, which also lists the classes shown
      # (`classes`, in the figures' colors).
      - id: semantics
        name: Segmentation
        mark: A
        color: iron-gray
        on: white
        label: true
        model: VidEoMT (DINOv3 VIPSeg)
        link: https://github.com/tue-mps/videomt
        specs:
          - { k: Resolution, v: 1152 × 720 }
        docs: https://radarml.github.io/tartanstar/format/derived/#panoptic-segmentation
        examples: [images/labels/semantics-1.webp, images/labels/semantics-2.webp,
          images/labels/semantics-3.webp, images/labels/semantics-4.webp]
        classes:
          - { name: ground, color: "#98fb98" }
          - { name: floor, color: "#804080" }
          - { name: stairs, color: "#faaa1e" }
          - { name: wall, color: "#464646" }
          - { name: ceiling, color: "#40aaa0" }
          - { name: pole, color: "#999999" }
          - { name: vegetation, color: "#6b8e23" }
          - { name: sky, color: "#4682b4" }
          - { name: person, color: "#dc143c" }
          - { name: object, color: "#be9999" }
      - id: depth
        name: Depth
        mark: B
        color: iron-gray
        on: white
        label: true
        model: Fast-FoundationStereo
        link: https://nvlabs.github.io/Fast-FoundationStereo/
        specs:
          - { k: Resolution, v: 960 × 600 }
        docs: https://radarml.github.io/tartanstar/format/derived/#disparity-maps
        examples: [images/labels/depth-1.webp, images/labels/depth-2.webp,
          images/labels/depth-3.webp, images/labels/depth-4.webp]
        # Magma, near (bright) to far, as in label_examples.py.
        ramp:
          from: Near
          to: Far
          colors: ["#fcfdbf", "#fe9f6d", "#de4968", "#8c2981", "#3b0f70",
            "#000004"]
      - id: pose
        name: Human pose
        mark: C
        color: iron-gray
        on: white
        label: true
        model: YOLO pose
        specs:
          - { k: Keypoints, v: 17 (COCO) }
        docs: https://radarml.github.io/tartanstar/format/derived/#human-pose
        examples: [images/labels/pose-1.webp, images/labels/pose-2.webp,
          images/labels/pose-3.webp, images/labels/pose-4.webp]

# TODO: in the citation in the body, fill in the arXiv ID (as in the paper
# button above), and confirm the title and year.
---

## Citation

If you use Tartan* in your research, please cite our paper.

=== "BibTeX"

    ```bibtex
    @article{huang2026tartanstar,
      title   = {Tartan*: Scaling Multimodal Perception with 100h of Radar, Thermal, and Event Data},
      author  = {Huang, Jui-Te and Maheshwari, Parv and Huang, Tianshu and
                 Kim, Jihwan and Lee, Eungchang Mason and Shaikh, Ayaan and
                 Shin, Gunhee and Bhandari, Kritan and Murugan, Mayuri and
                 Chartier, Trevor and Hemkumar, Geethika and Chang, Bill and
                 Cai, Jiting and Ebiyau, Brian and Fei, Xiang and Ahn, Sejun and
                 Kwon, Hyeokjoon and Leone, Nicholas and Yuan, Junbin and
                 Kaess, Michael and Khattak, Shehryar and Scherer, Sebastian and
                 Wang, Wenshan and Rowe, Anthony},
      journal = {arXiv preprint arXiv:XXXX.XXXXX},
      year    = {2026}
    }
    ```

=== "Plain text"

    ``` { .text .ts-wrap }
    J.-T. Huang, P. Maheshwari, T. Huang, J. Kim, E. M. Lee, A. Shaikh, G. Shin, K. Bhandari, M. Murugan, T. Chartier, G. Hemkumar, B. Chang, J. Cai, B. Ebiyau, X. Fei, S. Ahn, H. Kwon, N. Leone, J. Yuan, M. Kaess, S. Khattak, S. Scherer, W. Wang, and A. Rowe. Tartan*: Scaling Multimodal Perception with 100h of Radar, Thermal, and Event Data. arXiv preprint arXiv:XXXX.XXXXX, 2026.
    ```

The dataset is released under [CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/) and the SDK under the MIT license.
