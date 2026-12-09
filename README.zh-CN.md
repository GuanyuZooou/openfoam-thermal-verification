# 怎样判断一次传热仿真是否可信？

[English](README.md) · 简体中文

我的研究背景是材料传热的有限元建模。我想把用独立证据核查模型的习惯带到 OpenFOAM 的单元中心有限体积法中，从单元面追踪热量和质量通量。有解析解时，我将数值结果与解析解对照。面对耦合模型，我用守恒核算检查进入系统的热量和质量去了哪里。

一个粗网格辐射房间算例停算时，壁面能量不平衡仍有 **7.96%**，超过 **5%** 的验收限值。从原检查点续算并收紧焓方程的停止判据后，在相同网格和角度离散下，不平衡降到 **0.918%**。[查看两次计算](#room) · [打开图文案例](https://guanyuzooou.github.io/openfoam-thermal-verification/zh-cn.html)

<a id="room"></a>

## 为什么辐射房间停算后仍未通过检查？

粗网格房间算例用有限体积离散坐标法（fvDOM）模拟参与性介质中的辐射。按原有设置，计算在第 638 次迭代停止。审计对带符号的壁面功率求和，再将净功率的绝对值除以所有正功率之和。求解器已满足停止条件，但按这一定义得到的 **7.96%** 仍高于 **5%** 的验收限值。方程残差反映数值求解的进展，壁面收支则独立核查进出房间的热功率。

续算从第 638 次迭代的检查点开始，将焓方程的外迭代残差目标从 **10⁻³ 收紧到 10⁻⁴**，并将迭代上限从 **1,000 提高到 1,600**。到第 **1,389** 次迭代时，壁面能量不平衡降为 **0.918%**。两次计算均使用 **1,192 个网格单元和 8 个辐射方向**。[终点数据](evidence/data/radiation_endpoints.csv) · [带符号的壁面功率历程](evidence/data/radiation_wall_history.csv) · [续算图](evidence/figures/fvdom-continuation/hotRadiationRoomFvDOM-conservation.png)

## 后向台阶怎样暴露了另一处守恒问题？

原版算例在第 287 次迭代结束，进出口相对体积流量不平衡为 **3.46 × 10⁻⁵**，高于 **10⁻⁵** 的限值。审计将进出口带符号体积流量之和取绝对值，再除以指定的入口体积流量。重启时，压力求解的绝对容差设为 **10⁻¹⁰**，相对容差设为 **0**。再迭代一次便通过了同一项检查，进出口流量在记录精度下大小相等、符号相反。[终点数据](evidence/data/pitz_endpoints.csv) · [流量历程](evidence/data/pitz_flux_history.csv)

## 怎样核查导热与表面辐射？

三个稳态平板基准分别考察均质导热、双材料完全结合界面的导热，以及灰体表面辐射散热。独立解分别来自傅里叶导热定律、串联热阻，以及导热功率与斯特藩–玻尔兹曼表面辐射功率的平衡关系。网格和发射率扫描的 **21 组算例全部通过**。在这些采用正交网格、温度剖面为线性或分段线性的理想基准中，单元温度的最大绝对误差为 **2.17 × 10⁻⁸ K**。[扫描数据](evidence/data/thermal_sweep.csv) · [发射率响应](evidence/figures/thermal-sweep/radiation-emissivity-sweep.png) · [参考解推导](docs/verification-primer.md)

## 瞬态流固耦合中，输入的热量去了哪里？

共轭传热算例中，体积热源在 **7 s** 时向固体圆柱输入 **19.60 W**，其中 **18.51 W** 经流固界面流出，固体仍以 **1.09 W** 的速率储存热量。储热率由实际固体网格体积和温度的后向差分计算，与欧拉时间离散一致。固体的相对能量不平衡为 **1.53 × 10⁻⁶**。审计还在流体侧单独积分接收到的热功率，用来核查界面传热。[终点数据](evidence/data/cht_endpoint.csv) · [功率历程](evidence/data/cht_energy_history.csv) · [热收支图](evidence/figures/cht/coolingCylinder2D-conservation.png)

## 一套可以复用的工程流程

**定义物理问题 → 建立独立参考解或收支方程 → 设定验收标准 → 运行并记录 → 检查网格、残差、场量和守恒 → 诊断未通过项 → 调整并复核 → 归档证据。**

版本锁文件记录 OpenFOAM 软件包和上游教程的修订版本。Python 运行脚本准备各算例、收集求解诊断，并在 `verification.json) 中写下验收结果。公开 CSV 来自归档记录，来源清单保留了各归档的 SHA-256 和其中的文件路径。初次计算和各次复算都有独立记录，可以沿着证据追查设置并复核同一项指标。[环境锁文件](environment/openfoam-lock.json) · [Python 运行脚本](scripts/run.py) · [数据与来源](evidence/README.md)

## 这些证据能支持什么结论？

- **数值验证（numerical verification）**。平板基准及[黏弹性泊肃叶流的前 3 s](evidence/data/poiseuille_endpoint.csv)检查数值结果与指定数学模型的独立解是否一致。极小的平板误差反映这些理想算例的表现。复杂模型的预测精度需要另外评估。
- **物理一致性（physical consistency）**。圆柱、后向台阶和房间的审计检查已记录工况下的收支。圆柱采用官方的 **0.01 s** 时间步。**104,000 个单元、60 个辐射方向**的房间模型仅完成网格检查和求解启动。房间的空间网格和角度离散收敛、瞬态算例的时间步敏感性仍待研究。
- **实验验证（experimental validation）**。模型预测与实测数据的对照仍待开展。

## 我的贡献与 AI 的使用

我基于自己的有限元建模背景发起项目、界定范围，并明确要求从官方 CFD 算例逐步推进到传热、锁定环境并支持复现，以及在接受结果前核查解析解和物理守恒。我决定了公开发布的方向，并要求让读者看得到工程决策的过程和证据。

我将 Codex 用作技术助手。它提出并实现了算例变体和求解设置的调整，编写了 Python 运行、诊断和绘图代码，在锁定版本的 Ubuntu 虚拟环境中执行计算，并完成了有记录的数值检查及发布核查。官方流动、圆柱和房间算例及求解器由 OpenFOAM Foundation 提供。[第三方署名](THIRD_PARTY.md)

## 查看证据或复现

[技术报告（英文）](REPORT.md) · [复现指南（英文）](docs/reproduce.md) · [数据、图表与来源（英文）](evidence/README.md)

用 Ubuntu 24.04 LTS amd64 上锁定的 **OpenFOAM Foundation 13，补丁 20260624** 环境，可先运行一个解析基准。

```bash
source /opt/openfoam13/etc/bashrc
python3 scripts/run.py preflight
python3 scripts/run.py run conduction --output runs/conduction
```

复现指南给出了完整扫描、限定范围的官方算例和两项重启检查的命令。图表来源和 CSV 可直接在 GitHub 上查看。
