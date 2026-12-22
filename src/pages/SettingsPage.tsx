import { useState } from 'react';
import { CircleAlert, Database, RefreshCw, ShieldCheck } from 'lucide-react';
import { api } from '../api/client';
import { useApi } from '../hooks/useApi';
import type { ProviderStatus, SystemStatus } from '../types';
import { PageHeader } from '../components/PageHeader';
import { BackupPanel } from '../components/settings/BackupPanel';
import { DiagnosticsPanel } from '../components/settings/DiagnosticsPanel';
import { PerformancePanel } from '../components/settings/PerformancePanel';
import { AccessibilityPanel } from '../components/settings/AccessibilityPanel';
import { ErrorState, LoadingState } from '../components/StateViews';
import { fmtDateTime } from '../lib/format';

function providerStateLabel(provider: ProviderStatus): string {
  if (provider.state === 'ok') return '正常';
  if (provider.state === 'error') return '不可用';
  return '未检测';
}

function providerStateClass(provider: ProviderStatus): string {
  if (provider.state === 'ok') return 'state-ok';
  if (provider.state === 'error') return 'state-error';
  return 'state-unknown';
}

export function SettingsPage() {
  const status = useApi(() => api.get<SystemStatus>('/api/system/status'), []);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState<string | null>(null);

  async function checkProviders() {
    if (checking) return;
    setChecking(true);
    setCheckError(null);
    try {
      const response = await api.post<SystemStatus>('/api/system/providers/check');
      status.setData(response);
    } catch (err) {
      setCheckError(err instanceof Error ? err.message : String(err));
    } finally {
      setChecking(false);
    }
  }

  const data = status.data;

  return (
    <div className="page">
      <PageHeader
        title="设置与数据源"
        subtitle="只读研究模式：不连接券商账户、不下单、不触碰资金；所有数据与配置都保存在本机。"
        actions={
          <>
            <button type="button" className="btn" onClick={status.reload} disabled={status.loading}>
              <RefreshCw size={14} className={status.loading ? 'spin' : ''} />
              刷新
            </button>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void checkProviders()}
              disabled={checking}
            >
              <RefreshCw size={14} className={checking ? 'spin' : ''} />
              {checking ? '正在检测…' : '检测数据源连接'}
            </button>
          </>
        }
      />

      {checkError && <div className="banner banner-warn">{checkError}</div>}
      {data?.trading_calendar?.warning && (
        <div className="banner banner-warn calendar-warning" role="status">
          {data.trading_calendar.warning}
        </div>
      )}
      {status.loading && !data && <LoadingState text="正在读取系统状态…" />}
      {status.error && !data && <ErrorState message={status.error} onRetry={status.reload} />}

      {data && (
        <>
          <div className="stat-cards">
            <div className="stat-card">
              <div className="stat-label">运行模式</div>
              <div className="stat-card-value">
                {data.runtime.force_demo ? '演示模式' : '自动数据源'}
              </div>
              <div className="stat-card-sub">
                {data.runtime.force_demo
                  ? 'TRADEGAME_OFFLINE 已开启，全部使用模拟数据'
                  : '优先 BaoStock → AkShare，失败自动回退演示数据'}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">应用版本</div>
              <div className="stat-card-value num">v{data.app.version}</div>
              <div className="stat-card-sub">只读研究版（不连接账户、不下单）</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">教程章节</div>
              <div className="stat-card-value num">{data.docs_count} <span className="unit">章</span></div>
              <div className="stat-card-sub">理论 + 实操 + 自测题</div>
            </div>
            <div className="stat-card">
              <div className="stat-label">本地行情缓存</div>
              <div className="stat-card-value num">{data.cache.files} <span className="unit">个文件</span></div>
              <div className="stat-card-sub">{data.cache.size_mb.toFixed(2)} MB · 最近更新 {fmtDateTime(data.cache.latest_updated)}</div>
            </div>
          </div>

          <div className="settings-grid">
            <section className="panel">
              <div className="panel-header">
                <div>
                  <div className="panel-title">
                    <Database size={15} className="accent-icon" />
                    数据源状态
                  </div>
                  <div className="panel-subtitle">
                    每次真实取数的成功 / 失败都会实时更新这里；连续失败后会进入短暂冷却，避免反复等待。
                  </div>
                </div>
              </div>
              <div className="provider-list">
                {data.providers.map((provider) => (
                  <div key={provider.name} className="provider-row">
                    <div className="provider-main">
                      <div className="provider-title">
                        <span className={`status-dot ${providerStateClass(provider)}`} />
                        <strong>{provider.label}</strong>
                        <span className={`badge ${provider.state === 'ok' ? 'badge-live' : provider.state === 'error' ? 'badge-error' : 'badge-muted'}`}>
                          {providerStateLabel(provider)}
                        </span>
                      </div>
                      <p className="provider-note">{provider.note}</p>
                      {provider.last_error && (
                        <p className="provider-error">
                          <CircleAlert size={12} /> {provider.last_error}
                        </p>
                      )}
                    </div>
                    <dl className="provider-meta">
                      <dt>最近检测</dt>
                      <dd>{fmtDateTime(provider.last_checked)}</dd>
                      <dt>延迟</dt>
                      <dd>{provider.latency_ms != null ? `${provider.latency_ms.toFixed(0)} ms` : '—'}</dd>
                      <dt>成功 / 失败</dt>
                      <dd>{provider.success_count} / {provider.error_count}</dd>
                    </dl>
                  </div>
                ))}
              </div>
              <p className="footnote">
                「检测数据源连接」会实际查询 BaoStock 的小段历史数据；AkShare 只验证 Python 模块能否加载，真实连通性会在取数时自动验证。
              </p>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">运行环境与本机数据</div>
              </div>
              <dl className="kv kv-wide">
                <dt>运行模式</dt>
                <dd>{data.runtime.mode === 'demo' ? '强制演示（demo）' : '自动（auto）'}</dd>
                <dt>Python</dt>
                <dd className="num">{data.runtime.python}</dd>
                <dt>操作系统</dt>
                <dd>{data.runtime.platform}</dd>
                <dt>数据目录</dt>
                <dd><code>{data.data_dir}</code></dd>
                <dt>教程目录</dt>
                <dd><code>{data.docs_dir}</code></dd>
                <dt>交易日历</dt>
                <dd>
                  {data.trading_calendar?.available
                    ? `内置 A 股（${data.trading_calendar.start_date} ~ ${data.trading_calendar.end_date}，含法定节假日休市；超出范围按工作日近似）`
                    : '不可用，按工作日近似（法定节假日可能误判）'}
                </dd>
                <dt>默认历史起点</dt>
                <dd className="num">{data.runtime.history_start}</dd>
                <dt>缓存有效期</dt>
                <dd>{data.runtime.cache_ttl_hours} 小时</dd>
                <dt>自选数量</dt>
                <dd>{data.watchlist_count} 只</dd>
                <dt>数据策略</dt>
                <dd>{data.source_policy}</dd>
              </dl>
            </section>
          </div>

          <BackupPanel />

          <DiagnosticsPanel />

          <PerformancePanel />

          <AccessibilityPanel />

          <div className="settings-grid">
            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">
                  <ShieldCheck size={15} className="accent-icon" />
                  只读原则与数据合规
                </div>
              </div>
              <ul className="plain-list">
                <li><strong>只读研究：</strong>当前版本不接入任何券商、银行或基金销售账户，不具备下单与资金划转能力。</li>
                <li><strong>真实数据优先：</strong>历史行情按 BaoStock → AkShare 顺序尝试，均不可用时回退到内置演示数据。</li>
                <li><strong>演示数据必标注：</strong>所有模拟数据都会在界面显示「演示数据」标记；基金模块已接入东方财富公开场外基金净值/累计净值/费率/规模/经理，真实源失败时逐只回退缓存（标「缓存」）或明确标注的演示数据（标「演示」）。</li>
                <li><strong>本地存储：</strong>行情缓存、自选列表、每日复盘（`data/daily/reviews/`）、预警规则与日志（`data/daily/alerts.json`、`alert_log.json`）、关注池/选股方案、决策日志（`journal.jsonl`）、学习进度（`learning_progress.json`）、我的基金（`data/funds/my_funds.json`）、运行事件日志（`data/logs/events.jsonl`）及实验档案（`data/experiments/`）只写入本机数据目录，不上传任何服务器。安装版固定使用 `%APPDATA%\TradeGame\data`，安装/升级/卸载不会删除该目录；升级后首次启动会把旧版本备份到 `%APPDATA%\TradeGame\backups\`。AI 助手的模型配置（`data/ai/config.json`，API Key 仅本机 DPAPI 加密保存）、会话与自定义技能只保存在本机 `data/ai/`，不进入设置页备份或诊断包。</li>
                <li><strong>非商业用途：</strong>免费数据源一般仅允许个人学习研究使用，请勿将数据用于商业产品或对外分发。</li>
                <li><strong>风险提示：</strong>软件中的指标、回测与教程仅用于学习，不构成任何投资建议。</li>
              </ul>
              <div className="callout">
                <div className="callout-title">想体验纯离线 / 演示模式？</div>
                <p>
                  在启动前设置环境变量 <code>TRADEGAME_OFFLINE=1</code>（PowerShell：
                  <code>$env:TRADEGAME_OFFLINE=1; npm run dev</code>），所有行情都会使用内置确定性模拟数据，
                  适合没有网络时开发界面或验证流程。
                </p>
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">路线图</div>
              </div>
              <div className="roadmap-list">
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · 骨架与行情</span>
                  <span>Electron 桌面壳 + React 界面 + FastAPI 本地后端 + 教程/词典；真实历史日线、复权/周期、盘口与分时成交、资讯公告研报、资金流与 F10 基本面。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · 态势全景</span>
                  <span>指数分时三联、市场广度与温度、板块主线与板块详情、异动与资金流、自选实时观察池（分组/标签/排序/导入导出）、快讯公告与全市场拼音搜索。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · 研究实验室 2.0</span>
                  <span>收益归因（β/α）、10 因子与 PIT 财务、多因子合成（自定义权重/正交化/IC 加权）与相关性、市值·行业中性化、5 类策略回测与滚动前推、成本敏感性、事件研究、实验档案；学习中心含 10 章基础课程 + 12 讲经典专著研读（《投资科学》《期权、期货及其他衍生品》）与 72 条概念词典。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · 日常闭环 M1–M5</span>
                  <span>每日复盘草稿、观察池规则与预警中心、条件选股（候选池内）、决策/研究日志（5 条规则型可复盘提示）及 M5：学习中心第一周任务/章节自测自评/概念已读与后台进度保存、设置页本机数据备份导出/导入（v2 含我的基金，兼容导入 v1；merge/replace、核对预览、跳过明细，实验档案可选）。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · 基金真实净值</span>
                  <span>场外基金 10 只样本接入东方财富公开净值/累计净值、阶段收益、回撤/波动/夏普、管理/托管/销售服务费、规模与现任经理；逐只缓存，失败回退缓存或明确标注演示；教学星级为本页样本内夏普分位（非晨星官方评级）。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · ETF 资料</span>
                  <span>沪深 ETF 折溢价/IOPV（腾讯行情，注明盘中估算/收盘快照）、基金档案与费率、季报前十大股票/债券持仓；6 只权益指数 ETF 与黄金 ETF 518880（黄金9999 现货）提供近 1 年/近 3 年简化跟踪误差与跟踪偏离，债券/QDII 明确显示未计算原因（行情页「ETF 资料」`?tab=etf`）。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · 基金深度研究</span>
                  <span>基金页详情下方「基金深度研究」：风险调整收益（含索提诺/正收益日占比）、教学星级解释、简化风格箱（前十大持仓市值/PE/PB 代理，方法演示非晨星官方）、同类组经理/规模/费率对比；真实/缓存/演示逐项标注。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · 基金搜索与我的基金</span>
                  <span>基金页顶部可按 6 位代码/名称/拼音搜索任意场外基金（东财公开搜索 + 本地目录，失败回退并标注），加入本机「我的基金」（≤30 只、可移除、场内 ETF 拒绝并提示去行情页）；我的基金并入对比表、同类组、教学星级样本与深度研究。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · 基金经理与规模历史</span>
                  <span>研究面板新增「经理与规模历史」：现任经理卡（全职业生涯从业年限/在管规模/任期收益·同类平均·沪深300，源站口径提示）、近 5 季度规模条形与环比、基金经理变动一览（当前任期高亮）；失败仅该块不可用，演示数据标注。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · 基金对比</span>
                  <span>基金对比表可勾选 2–4 只基金并排比较：风险调整收益（近3年年化/波动/夏普/索提诺/最大回撤/卡玛/正收益日占比）、阶段收益、管理费率、规模、现任经理、教学星级（非晨星官方）、全样本/同类夏普排名、简化风格箱或原因；对比栏管理与移除联动，演示/缓存逐项标注。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · Windows 安装包与升级</span>
                  <span>NSIS 安装向导（当前用户安装，可选择目录）：安装产物仅包含编译后的前端 `dist`（app.asar）、Electron 运行时、PyInstaller 冻结后端与教程数据，不包含 `src/`、裸 `.py` 源码、测试或源码映射；检测到已安装时由安装器走更新模式并保留 `%APPDATA%\TradeGame\data`，升级前自动导出备份。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">已完成 · AI 助手与智能可达性</span>
                  <span>侧栏「AI 助手」`#/assistant`：OpenAI 兼容模型配置（API Base/Key/model、多配置、探测 /models、Windows DPAPI 本机密钥仅显示掩码）；流式对话、工具调用轨迹、来源/演示/缓存标注、会话本地保存；9 个内置 SKILL.md + zip 自定义技能；49 个只读工具覆盖系统/词典/教程/行情/基金/实验室/日常；MCP 端点 `/api/mcp` 与 `/mcp`（tools + 教程/技能资源）；全站标题栏「问 AI」带入当前页面上下文；工具全部只读，AI 配置/会话/技能不进备份与诊断包。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-warn">后续 · 待用户确认</span>
                  <span>基金模块 2.0 计划内 S5-009 搜索/我的基金、S5-010 经理/规模历史、S5-011 基金对比均已完成（2026-12-22）；可选 S5-012 部分完成：黄金 ETF 518880 已接入黄金9999 现货日线（1y/3y 跟踪误差），债券（000140 无历史）与 QDII（基准/时区非同口径）保留未计算原因。其他增强（如东财限流下的资金流真实备用源、代码签名/在线更新等）需单独确认后再排期。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-muted">后续 / 暂缓</span>
                  <span>衍生品专题暂缓（2026-12-20 决定）；Electron 安装包与自动更新按用户意见不急；本地模拟组合（S4-004）暂缓；2027 交易日历需在数据源发布后重跑更新脚本。</span>
                </div>
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
