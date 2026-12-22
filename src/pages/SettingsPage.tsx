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
                {data.runtime.force_demo ? '演示模式' : '自动模式'}
              </div>
              <div className="stat-card-sub">
                {data.runtime.force_demo
                  ? '使用内置模拟数据'
                  : '优先使用公开数据源，失败时回退缓存或演示数据'}
              </div>
            </div>
            <div className="stat-card">
              <div className="stat-label">应用版本</div>
              <div className="stat-card-value num">v{data.app.version}</div>
              <div className="stat-card-sub">只读研究版</div>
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
                    显示各数据源的连接状态与最近检测结果；连续失败时会短暂暂停重试。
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
                「检测数据源连接」会发起一次实际查询；AkShare 仅验证能否加载，连通性会在取数时自动验证。
              </p>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">运行环境与本地数据</div>
              </div>
              <dl className="kv kv-wide">
                <dt>运行模式</dt>
                <dd>{data.runtime.mode === 'demo' ? '演示模式' : '自动模式'}</dd>
                <dt>数据目录</dt>
                <dd><code>{data.data_dir}</code></dd>
                <dt>交易日历</dt>
                <dd>
                  {data.trading_calendar?.available
                    ? `${data.trading_calendar.start_date} ~ ${data.trading_calendar.end_date}（含法定节假日休市；${
                        data.trading_calendar.provisional_years?.length
                          ? `${data.trading_calendar.provisional_years.join('、')} 年为暂定，待交易所公告；`
                          : ''
                      }超出范围按工作日估算）`
                    : '未加载，按工作日估算（法定节假日可能不准确）'}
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
                <li><strong>只读研究：</strong>不接入券商、银行或基金销售账户，不支持下单与资金划转。</li>
                <li><strong>真实数据优先：</strong>历史行情优先使用 BaoStock、AkShare；均不可用时回退至内置演示数据。</li>
                <li><strong>状态标注：</strong>模拟数据标注「演示数据」，过期缓存标注「缓存」。基金净值、费率、规模与经理来自东方财富公开数据，失败时逐只回退缓存或演示数据。</li>
                <li><strong>本地存储：</strong>行情缓存、自选、复盘、预警、选股方案、日志、学习进度、我的基金、实验档案与 AI 配置均保存在本机，不上传。安装版数据位于系统用户数据目录，升级或卸载不会删除，升级前会自动备份。AI 配置、会话与自定义技能不进入备份或诊断包。</li>
                <li><strong>使用范围：</strong>免费数据源一般仅限个人学习研究使用，请勿用于商业分发。</li>
                <li><strong>风险提示：</strong>指标、回测与教程仅用于学习，不构成投资建议。</li>
              </ul>
              <div className="callout">
                <div className="callout-title">离线演示模式</div>
                <p>启动前设置环境变量 <code>TRADEGAME_OFFLINE=1</code>，应用将仅使用内置模拟数据，不访问网络。</p>
              </div>
            </section>

            <section className="panel">
              <div className="panel-header">
                <div className="panel-title">路线图</div>
              </div>
              <div className="roadmap-list">
                <div className="roadmap-item">
                  <span className="badge badge-live">行情与标的</span>
                  <span>指数、板块、个股与 ETF 行情、K 线与技术指标、盘口与分时成交、资讯公告研报、资金流与基本面。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">态势全景</span>
                  <span>指数分时、市场广度与温度、板块主线、异动与资金流、自选观察池（分组/标签/排序/导入导出）、快讯公告与全市场搜索。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">研究实验室</span>
                  <span>收益归因、因子检验、多因子合成与相关性、5 类策略回测与滚动前推、成本敏感性、事件研究、实验档案。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">日常闭环</span>
                  <span>每日复盘、预警中心、条件选股、决策日志、学习任务与进度、本机数据备份。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">学习中心</span>
                  <span>22 章系统课程（含《投资科学》《期权、期货及其他衍生品》研读）与 72 条概念词典。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">基金</span>
                  <span>场外基金真实净值、ETF 资料、基金深度研究、任意基金搜索与「我的基金」、经理与规模历史、2–4 只基金对比。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">桌面应用</span>
                  <span>Windows 安装与覆盖升级，保留用户数据并在升级前自动备份。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-live">AI 助手</span>
                  <span>OpenAI 兼容模型配置与模型探测；只读工具、内置技能与自定义技能；MCP 接口；对话记录保存在本机。</span>
                </div>
                <div className="roadmap-item">
                  <span className="badge badge-warn">后续计划</span>
                  <span>数据与研究可信度增强（待确认）；衍生品与本地模拟组合暂不在范围内。</span>
                </div>
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
