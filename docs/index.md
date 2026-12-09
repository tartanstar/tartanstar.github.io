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

# TODO: in the citation in the body, fill in the arXiv ID (as in the paper
# button above), and confirm the title and year.
---

## At a glance { #glance }

{{ section("glance") }}

## Explore the sensors { #sensors }

Tartan* combines conventional sensors (Stereo RGB and 128-beam lidar) with underexplored sensing modalities, including mmWave radar with raw time signals and a continuous-chirp modulation, high-resolution stereo thermal cameras, and high resolution, high event-rate stereo event cameras. We also provide rich pseudo-labels (stereo depth, panoptic segmentation, human pose), baseline trajectories (up to 4.8km in length) from a state-of-the-art lidar-visual-inertial SLAM system, and terrestrial laser scans for select sequences.

{{ section("sensors") }}

## Explore the trajectories { #trajectories }

Every recording comes with a baseline trajectory and point map from our lidar-visual-inertial SLAM system. Pick a recording to see its map, colored by height, and the path walked through it. The frames above the map were taken along the path: point at one to find it on the map, and click it to see that moment in every sensor.

{{ section("trajectory") }}

## Obtaining the dataset { #download }

The Tartan* dataset is not yet publicly available; please contact the authors for access.

## Citation

=== "BibTeX"

    ```bibtex
    @article{huang2026tartanstar,
      title   = {Tartan*: Scaling Multimodal Perception with 100h of Radar, Thermal, and Event Data},
      author  = {Huang, Jui-Te and Maheshwari, Parv and Huang, Tianshu and Kim, Jihwan and
                 Lee, Eungchang Mason and Shaikh, Ayaan and Shin, Gunhee and Bhandari, Kritan and
                 Murugan, Mayuri and Chartier, Trevor and Hemkumar, Geethika and Chang, Bill and
                 Cai, Jiting and Ebiyau, Brian and Fei, Xiang and Ahn, Sejun and Kwon, Hyeokjoon and
                 Leone, Nicholas and Yuan, Junbin and Kaess, Michael and Khattak, Shehryar and Scherer,
                 Sebastian and Wang, Wenshan and Rowe, Anthony},
      journal = {arXiv preprint arXiv:XXXX.XXXXX},
      year    = {2026}
    }
    ```

=== "Plain text"

    ``` { .text .ts-wrap }
    J.-T. Huang, P. Maheshwari, T. Huang, J. Kim, E. M. Lee, A. Shaikh, G. Shin, K. Bhandari, M. Murugan, T. Chartier, G. Hemkumar, B. Chang, J. Cai, B. Ebiyau, X. Fei, S. Ahn, H. Kwon, N. Leone, J. Yuan, M. Kaess, S. Khattak, S. Scherer, W. Wang, and A. Rowe. Tartan*: Scaling Multimodal Perception with 100h of Radar, Thermal, and Event Data. arXiv preprint arXiv:XXXX.XXXXX, 2026.
    ```
