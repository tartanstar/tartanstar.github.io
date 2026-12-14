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
    - text: Read the paper
      link: https://arxiv.org/abs/2612.14077
      primary: true
    - text: Read the documentation
      link: https://radarml.github.io/tartanstar/dataset
      primary: false
---

## At a glance { #glance }

{{ section("glance") }}

## Explore the sensors { #sensors }

Tartan* combines conventional sensors (Stereo RGB and 128-beam lidar) with underexplored sensing modalities, including mmWave radar with raw time signals and a continuous-chirp modulation, high-resolution stereo thermal cameras, and high resolution, high event-rate stereo event cameras. We also provide rich pseudo-labels (stereo depth, panoptic segmentation, human pose), baseline trajectories (up to 4.8km in length) from a state-of-the-art lidar-visual-inertial SLAM system, and terrestrial laser scans for select sequences.

{{ section("sensors") }}

## Explore the scenes { #trajectories }

{{ section("trajectory") }}

## Check the alignment { #alignment }

<<<<<<< HEAD
Every sensor drawn in the left RGB camera's pixels. Drag the line between sensors; the outlines should not break at it.
=======
Every sensor drawn on the left RGB camera's pixels at the same instant. Slide between them: the outlines stay put.
>>>>>>> 3c5079799be7d379080ec16a9293252f1921ebde

{{ section("alignment") }}

## Obtaining the dataset { #download }

The Tartan* dataset is not yet publicly available; we anticipate a public release in mid 2027.

[Notify me when available](https://forms.gle/J8fNyGCeSzCJaDKG7){ .md-button }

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
      journal = {arXiv preprint arXiv:2612.14077},
      year    = {2026}
    }
    ```

=== "Plain text"

    ``` { .text .ts-wrap }
    J.-T. Huang, P. Maheshwari, T. Huang, J. Kim, E. M. Lee, A. Shaikh, G. Shin, K. Bhandari, M. Murugan, T. Chartier, G. Hemkumar, B. Chang, J. Cai, B. Ebiyau, X. Fei, S. Ahn, H. Kwon, N. Leone, J. Yuan, M. Kaess, S. Khattak, S. Scherer, W. Wang, and A. Rowe. Tartan*: Scaling Multimodal Perception with 100h of Radar, Thermal, and Event Data. arXiv preprint arXiv:2612.14077, 2026.
    ```
