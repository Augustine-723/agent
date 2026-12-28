# RL / DRL、自主導航與機器人學外部研究簡報 #1

- **日期**：2026-12-28
- **對齊基準**：`RESEARCH_INTERESTS_PROFILE.json`（`df02b3a`，已移除 SUMO／交通號誌／路口控制）
- **方法**：公開來源唯讀檢索（`arXiv`、`IEEE RA-L`、`GitHub`）。**零下載或執行外部程式碼；未更動正式服務或排程。**
- **方法學閘門**：`RI-001 = OPEN`、`RI-002 = OPEN`。

---

## 1. World Models 與 LiDAR 自主導航（高度相關於 `TurtleBot3`）
- **論文**：*World Models for Autonomous Navigation of Terrestrial Robots from LIDAR observations*（arXiv, 2025）
- **關鍵技術**：將 **DreamerV3** 與 **VAE** 結合，把高維 LiDAR 掃描壓縮到潛在動態空間（latent transition space），透過想像展開（imagination-based rollout）提升 sample efficiency。
- **實驗證據**：已於模擬 **TurtleBot3** 導航管線驗證，相較純 model-free 基線（SAC/PPO/DDPG）降低所需互動樣本數。
- **限制與可證偽後續假設**：潛在模型在密集動態人群中的「想像偏差（imagination bias）」與分佈偏移尚未在真實硬體驗證；可對比 **MP-GatedGCN + PPO/SAC** 與 **latent world model rollout** 在未見人群密度下的碰撞率與 sample efficiency。
- **來源連結**：檢索頁面 [arXiv Search Ref](https://arxiv.org/search/?query=World+Models+for+Autonomous+Navigation+of+Terrestrial+Robots+from+LIDAR+observations&searchtype=all)（*正式引用前請以 arXiv PDF ID 覆核*）

## 2. Sim-to-Real 強化學習 vs. ROS 2 Nav2
- **論文**：*Sim-to-Real Reinforcement Learning for Local Mobile Robot Navigation in Dynamic Environments*（ECMR / arXiv, 2025）
- **關鍵技術**：系統性比較 DRL local planner 與業界標準 **ROS 2 Nav2** stack 在動態環境下的表現與 Sim-to-Real 轉移策略。
- **相關開源實作**：
  - [reiniscimurs/DRL-Robot-Navigation-ROS2](https://github.com/reiniscimurs/DRL-Robot-Navigation-ROS2)（SAC / TD3 於 ROS 2 Gazebo）
  - [SnehShukla2/TurtleBot3-Autonomous-Navigation-ROS2-SLAM-Nav2-Perception-Gazebo](https://github.com/SnehShukla2/TurtleBot3-Autonomous-Navigation-ROS2-SLAM-Nav2-Perception-Gazebo)（`slam_toolbox` + Nav2 + YOLO）
  - [CGainsWorks/ros2-warehouse-amr-sim](https://github.com/CGainsWorks/ros2-warehouse-amr-sim)（Cartographer + AMCL + DWB + EKF）
  - 官方基線：[ROBOTIS-GIT/turtlebot3](https://github.com/ROBOTIS-GIT/turtlebot3) / [turtlebot3_simulations](https://github.com/ROBOTIS-GIT/turtlebot3_simulations)

## 3. Real-to-Sim-to-Real 視覺導航與 Foundation World Models
- **論文 A**：*VR-Robo: A Real-to-Sim-to-Real Framework for Visual Robot Navigation and Locomotion*（IEEE RA-L, 2025）— 以 **3D Gaussian Splatting (3DGS)** 重建逼真數位分身，達成零樣本 RGB Sim-to-Real 導航轉移。
- **論文 B**：*Seeing-to-Experiencing (S2E)*（arXiv, 2026）— 結合離線影片預訓練與 3DGS 模擬器中的線上 RL post-training，補強影片 foundation model 缺乏反事實動作推理（counterfactual action reasoning）的限制。
- **論文 C**：*Scaling Sim-to-Real VLA Reinforcement Learning with Generative 3D Worlds*（arXiv, 2026）— 結合網際網路規模預訓練與生成式 3D 模擬世界，縮小 VLA 的 Sim-to-Real 落差。

## 4. 群眾／社交導航（GNN / Attention / 不確定性感知）趨勢
- **核心方向（2025–2026 arXiv）**：
  - **Spatial-Temporal Graph + Attention**：動態加權鄰近行人之威脅程度與意圖，降低密集人群的 *freezing robot problem*。
  - **OOD 安全與不確定性感知**：結合 **conformal prediction**、**probabilistic ensembles** 與 online risk adaptation，因應人群密度與速度分佈偏移。
  - **Hybrid Learning-Optimization**：將 GNN-RL 策略與 **MPC / RRT** 結合，兼顧社交意圖推理與低階運動學安全約束。

## 5. 誠實限制與下一步
- 以上皆屬公開檢索摘要；**引用精確實驗數據或論文 ID 前需直接下載/檢視原始 arXiv PDF**。
- 本簡報亦同步寫入 `~/.duo-research/autodev_receipts/rli-emerging-rl-nav-generalization-brief.md` 供 Discord 隨時調取。
