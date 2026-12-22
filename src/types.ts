export type InstrumentType = 'index' | 'etf' | 'stock' | 'fund';

export interface Instrument {
  symbol: string;
  code: string;
  name: string;
  type: InstrumentType;
  exchange: string;
  asset_class: string;
  currency?: string;
  description: string;
  pinyin?: string;
}

export interface Quote {
  symbol: string;
  name?: string;
  price: number;
  change: number;
  pct_chg: number | null;
  date: string;
  spark: number[];
  source: string;
  source_label: string;
  is_demo: boolean;
}

export interface InstrumentDetail extends Instrument {
  quote: Quote;
}

export interface KlineBar {
  date: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number | null;
  amount: number | null;
  pct_chg: number | null;
}

export type KlinePeriod = 'daily' | 'weekly' | 'monthly' | 'm1' | 'm5' | 'm15' | 'm30' | 'm60';

export interface KlineResponse {
  symbol: string;
  code: string;
  name: string;
  type: InstrumentType;
  period: KlinePeriod;
  adjust: 'qfq' | 'hfq' | 'none';
  adjust_label: string;
  range: string;
  requested_start: string;
  requested_end: string;
  start: string | null;
  end: string | null;
  count: number;
  source: string;
  source_label: string;
  is_demo: boolean;
  updated_at: string;
  bars: KlineBar[];
}

export interface MarketStatus {
  phase: string;
  label: string;
  is_trading: boolean;
  is_trade_day?: boolean;
  trade_date: string;
  server_time: string;
  calendar?: {
    source: string;
    start_date: string;
    end_date: string;
    covered: boolean;
    is_trade_day: boolean;
    note: string;
  };
}

export interface Provenance {
  source: string;
  source_label: string;
  is_demo: boolean;
  stale?: boolean;
  as_of?: string;
  trade_date?: string;
}

export interface IndexQuote {
  symbol: string;
  code: string;
  name: string;
  price: number;
  prev_close: number | null;
  open: number | null;
  high: number | null;
  low: number | null;
  change: number | null;
  pct_chg: number | null;
  amount: number | null;
  volume: number | null;
  turnover: number | null;
  pe: number | null;
  pb: number | null;
  time: string | null;
  spark: number[];
}

export interface IndexStripResponse extends Provenance {
  items: IndexQuote[];
  market_status: MarketStatus;
  trade_date: string;
}

export interface IntradayPoint {
  time: string;
  price: number;
  avg_price: number;
  volume: number;
  amount: number;
}

export interface IntradayResponse extends Provenance {
  symbol: string;
  code: string;
  name: string;
  type: InstrumentType;
  trade_date: string;
  prev_close: number;
  open: number;
  high: number;
  low: number;
  price: number;
  change: number;
  pct_chg: number;
  points: IntradayPoint[];
  total_volume: number;
  total_amount: number;
}

export type ImportanceLevel = 'high' | 'normal';

export interface ImportanceFields {
  importance?: ImportanceLevel;
  importance_reason?: string | null;
  importance_rule?: 'keyword' | 'rating' | string;
}

export interface DisclosureAnnouncements {
  items: AnnouncementItem[];
  count: number;
  codes: string[];
  note: string;
  high_count?: number;
  has_more?: boolean;
  next_offset?: number | null;
  page_size?: number;
  importance_note?: string;
  source?: string;
  source_label?: string;
  is_demo?: boolean;
  stale?: boolean;
}

export interface DisclosureNews {
  items: NewsItem[];
  scanned: number;
  keywords: string[];
  matched_count: number;
  note: string;
  high_count?: number;
  has_more?: boolean;
  next_offset?: number | null;
  page_size?: number;
  importance_note?: string;
  source?: string;
  source_label?: string;
  is_demo?: boolean;
  stale?: boolean;
}

export interface DisclosureReport extends ImportanceFields {
  id: string;
  title: string;
  org: string;
  published_at: string | null;
  rating: string | null;
  s_rating: string | null;
  eps_this: number | null;
  pe_this: number | null;
  eps_next: number | null;
  pe_next: number | null;
  industry: string | null;
  researcher: string | null;
  url: string | null;
}

export interface DisclosureReports {
  items: DisclosureReport[];
  count: number;
  note: string;
  high_count?: number;
  has_more?: boolean;
  next_offset?: number | null;
  page_size?: number;
  importance_note?: string;
  source?: string;
  source_label?: string;
  is_demo?: boolean;
  stale?: boolean;
}

export interface DisclosureMoreResponse extends Provenance {
  symbol: string;
  section: 'announcements' | 'reports';
  offset: number;
  limit: number;
  page: number;
  items: Array<AnnouncementItem | DisclosureReport>;
  count: number;
  has_more: boolean;
  next_offset: number | null;
  note: string;
  importance_note?: string;
  trade_date?: string;
}

export interface DisclosureResponse extends Provenance {
  symbol: string;
  code: string;
  name: string;
  type: InstrumentType;
  exchange: string;
  asset_class: string;
  currency?: string;
  announcements: DisclosureAnnouncements;
  news: DisclosureNews;
  reports: DisclosureReports;
  trade_date?: string;
}

export interface FundamentalProfile {
  org_name: string | null;
  org_name_en: string | null;
  former_name: string | null;
  industry: string | null;
  industry_csrc: string | null;
  market: string | null;
  security_type: string | null;
  chairman: string | null;
  president: string | null;
  legal_person: string | null;
  secretary: string | null;
  reg_capital: number | null;
  employees: number | null;
  website: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  reg_address: string | null;
  province: string | null;
  profile: string | null;
  business_scope: string | null;
  found_date: string | null;
  listing_date: string | null;
  issue_price: number | null;
}

export interface FinancialReportRow {
  report_date: string | null;
  report_name: string;
  notice_date: string | null;
  eps: number | null;
  bps: number | null;
  ocf_per_share: number | null;
  revenue: number | null;
  revenue_yoy: number | null;
  net_profit: number | null;
  net_profit_yoy: number | null;
  deducted_profit: number | null;
  deducted_yoy: number | null;
  roe: number | null;
  gross_margin: number | null;
  net_margin: number | null;
  debt_ratio: number | null;
  current_ratio: number | null;
  quick_ratio: number | null;
}

export interface FundamentalValuation {
  price: number | null;
  pe: number | null;
  pb: number | null;
  total_market_cap: number | null;
  float_market_cap: number | null;
  timestamp: string | null;
}

export interface FundamentalsResponse extends Provenance {
  symbol: string;
  code: string;
  name: string;
  currency: string;
  profile: FundamentalProfile;
  reports: FinancialReportRow[];
  valuation: FundamentalValuation | null;
  note: string;
  trade_date?: string;
}

export interface SectorFinancialItem {
  symbol: string;
  code: string;
  name: string;
  pct_chg: number | null;
  price: number | null;
  report_name: string | null;
  report_date: string | null;
  notice_date: string | null;
  revenue: number | null;
  revenue_yoy: number | null;
  net_profit: number | null;
  net_profit_yoy: number | null;
  deducted_profit: number | null;
  deducted_yoy: number | null;
  roe: number | null;
  gross_margin: number | null;
  net_margin: number | null;
  debt_ratio: number | null;
  current_ratio: number | null;
  quick_ratio: number | null;
  eps: number | null;
  bps: number | null;
  ocf_per_share: number | null;
  source: string;
  source_label: string;
  is_demo: boolean;
  stale: boolean;
}

export interface SectorFinancialSkipped {
  symbol: string;
  code: string | null;
  name: string | null;
  reason: string;
}

export interface SectorFundamentalsResponse extends Provenance {
  code: string;
  name: string;
  requested: number;
  selected: number;
  items: SectorFinancialItem[];
  skipped: SectorFinancialSkipped[];
  medians: {
    revenue_yoy: number | null;
    net_profit_yoy: number | null;
    roe: number | null;
    gross_margin: number | null;
    net_margin: number | null;
    debt_ratio: number | null;
  } | null;
  median_samples: Record<string, number>;
  report_periods: string[];
  period_mixed: boolean;
  basis: string;
  partial: boolean;
  real_count: number;
  demo_count: number;
  sector_source: string | null;
  sector_source_label: string | null;
  note: string;
  trade_date?: string;
}

export interface FundFlowDay {
  date: string;
  main_net: number | null;
  small_net: number | null;
  medium_net: number | null;
  large_net: number | null;
  super_large_net: number | null;
  main_ratio: number | null;
  small_ratio: number | null;
  medium_ratio: number | null;
  large_ratio: number | null;
  super_large_ratio: number | null;
  close: number | null;
  pct_chg: number | null;
}

export interface FundFlowWindow {
  days: number;
  start_date: string | null;
  end_date: string | null;
  main_net: number | null;
  super_large_net: number | null;
  large_net: number | null;
  medium_net: number | null;
  small_net: number | null;
}

export interface FundFlowResponse extends Provenance {
  symbol: string;
  code: string;
  name: string;
  currency: string;
  days: FundFlowDay[];
  windows: Record<'1' | '3' | '5' | '10', FundFlowWindow>;
  latest: FundFlowDay | null;
  note: string;
  trade_date?: string;
}

export interface OrderBookLevel {
  price: number;
  volume: number;
}

export interface TradeTick {
  time: string;
  price: number;
  volume: number;
  amount: number | null;
  side: 'buy' | 'sell' | 'neutral';
}

export interface TapeResponse extends Provenance {
  symbol: string;
  code: string;
  name: string;
  type: InstrumentType;
  exchange: string;
  asset_class: string;
  currency?: string;
  price: number | null;
  prev_close: number | null;
  change: number | null;
  pct_chg: number | null;
  timestamp: string | null;
  bids: OrderBookLevel[];
  asks: OrderBookLevel[];
  volume_unit: string;
  trades: TradeTick[];
  trade_count: number;
  book_supported: boolean;
  trades_supported: boolean;
  note: string;
  trade_date?: string;
}

export interface BreadthTemperature {
  score: number;
  label: string;
  components: {
    advance_ratio: number;
    limit_score: number;
    index_score: number;
    index_pct_avg: number;
  };
  formula: string;
  note: string;
}

export interface BreadthMarket {
  name: string;
  up: number;
  down: number;
  flat: number;
}

export interface BreadthResponse extends Provenance {
  trade_date: string;
  up: number;
  down: number;
  flat: number;
  by_market: BreadthMarket[];
  limit_up: number;
  limit_down: number;
  broken_limit_up: number;
  multi_board: number;
  max_board: number;
  amount_total: number;
  index_pct_avg: number;
  temperature: BreadthTemperature;
}

export interface SectorLeadStock {
  symbol: string;
  code: string;
  name: string;
  pct_chg: number | null;
}

export interface SectorItem {
  code: string;
  name: string;
  pct_chg: number | null;
  main_inflow: number | null;
  lead_stock: SectorLeadStock | null;
}

export interface SectorsResponse extends Provenance {
  kind: 'industry' | 'concept' | 'region' | string;
  label: string;
  items: SectorItem[];
  trade_date: string;
}

export interface EquityMover {
  symbol: string;
  code: string;
  name: string;
  price: number | null;
  pct_chg: number | null;
  volume: number | null;
  amount: number | null;
  turnover: number | null;
  pe: number | null;
  volume_ratio: number | null;
  change_5m: number | null;
  speed: number | null;
  main_inflow: number | null;
  main_inflow_ratio: number | null;
}

export interface SectorMember extends EquityMover {}

export interface SectorStats {
  up: number;
  down: number;
  flat: number;
  avg_pct: number | null;
  amount_total: number | null;
  basis: string;
  partial: boolean;
}

export interface SectorDetailResponse extends Provenance {
  code: string;
  name: string;
  pct_chg: number | null;
  main_inflow: number | null;
  lead_stock?: SectorLeadStock | null;
  members: SectorMember[];
  members_total?: number | null;
  members_partial?: boolean;
  stats?: SectorStats | null;
  trade_date: string;
}

export interface MoversResponse extends Provenance {
  metric: 'speed' | 'change_5m' | 'amount' | string;
  label: string;
  items: EquityMover[];
  trade_date: string;
}

export interface MoneyFlowResponse extends Provenance {
  period: string;
  period_label?: string;
  pct_label?: string;
  limit: number;
  inflow: EquityMover[];
  outflow: EquityMover[];
  trade_date: string;
}

export interface PerformanceRouteStat {
  method: string;
  route: string;
  count: number;
  error_count: number;
  p50_ms: number | null;
  p95_ms: number | null;
  p99_ms: number | null;
  max_ms: number | null;
  avg_ms: number | null;
  last_ms: number | null;
  last_status: number;
  last_at: string;
}

export interface PerformanceRequestsSummary {
  count: number;
  p50_ms: number | null;
  p95_ms: number | null;
  p99_ms: number | null;
  max_ms: number | null;
  avg_ms: number | null;
  total_requests: number;
  error_requests: number;
  samples_kept: number;
  sample_capacity: number;
}

export interface PerformanceSnapshot {
  format: string;
  version: number;
  generated_at: string;
  app: { name: string; version: string };
  runtime: {
    python: string;
    platform: string;
    process_uptime_seconds: number;
    metrics_uptime_seconds?: number;
    boot_seconds: number | null;
    boot_basis?: string | null;
    metrics_started_at: string;
    process_started_at?: string;
    sample_capacity: number;
  };
  requests: {
    overall: PerformanceRequestsSummary;
    routes: PerformanceRouteStat[];
    routes_total: number;
  };
  notes: string[];
}

export interface NewsItem extends ImportanceFields {
  id: string;
  title: string;
  summary: string;
  published_at: string | null;
  url: string | null;
  tags: string[];
}

export interface NewsResponse extends Provenance {
  items: NewsItem[];
  count: number;
}

export interface AnnouncementStock {
  symbol: string;
  code: string;
  name: string;
}

export interface AnnouncementItem extends ImportanceFields {
  id: string;
  title: string;
  published_at: string | null;
  display_time?: string | null;
  url: string | null;
  category?: string | null;
  stocks: AnnouncementStock[];
}

export interface AnnouncementsResponse extends Provenance {
  items: AnnouncementItem[];
  codes: string[];
  note?: string;
  trade_date?: string;
}

export interface WatchlistItem extends Instrument {
  price: number | null;
  change: number | null;
  pct_chg: number | null;
  date: string | null;
  spark: number[];
  source: string;
  source_label: string;
  is_demo: boolean;
  error?: string;
  amount?: number | null;
  turnover?: number | null;
  pe?: number | null;
  volume?: number | null;
  prev_close?: number | null;
  open?: number | null;
  high?: number | null;
  low?: number | null;
  amplitude?: number | null;
  volume_ratio?: number | null;
  limit_up?: number | null;
  limit_down?: number | null;
  group?: string;
  note?: string;
  tags?: string[];
}

export interface WatchlistResponse extends Partial<Provenance> {
  items: WatchlistItem[];
  groups?: string[];
  updated_at: string;
  market_status?: MarketStatus;
  imported?: number;
  skipped?: string[];
  mode?: string;
  affected?: number;
  missing?: string[];
  group?: string;
}

export interface WatchlistExport {
  version: number;
  exported_at: string;
  symbols: string[];
  meta: Record<string, { group?: string; note?: string; tags?: string[] }>;
}

export interface MarketIndexSnapshot {
  symbol: string;
  code: string;
  name: string;
  price: number;
  change: number;
  pct_chg: number | null;
  date: string;
  spark: number[];
  source: string;
  is_demo: boolean;
}

export interface MarketBreadth {
  date: string;
  up: number;
  down: number;
  flat: number;
  limit_up: number;
  limit_down: number;
  total: number;
  source: string;
  is_demo: boolean;
  note: string;
}

export interface MarketOverview {
  indices: MarketIndexSnapshot[];
  breadth: MarketBreadth;
  source: string;
  source_label: string;
  is_demo: boolean;
  market_date: string | null;
  updated_at: string;
}

export interface FundMetrics {
  return_1m: number | null;
  return_3m: number | null;
  return_6m: number | null;
  return_1y: number | null;
  return_3y_annualized: number | null;
  annualized_vol: number;
  max_drawdown: number;
  sharpe: number | null;
  calmar: number | null;
}

export interface FundNavPoint {
  date: string;
  nav: number;
  unit_nav?: number | null;
}

export interface FundItem {
  symbol: string;
  code: string;
  name: string;
  category: string;
  company: string;
  fee_rate: number | null;
  custody_fee: number | null;
  sales_service_fee: number | null;
  fee_source: string;
  benchmark: string;
  risk: string;
  description: string;
  rating: number | null;
  rating_note: string;
  aum: number | null;
  aum_date: string | null;
  managers: string[];
  source: string;
  source_label: string;
  is_demo: boolean;
  stale: boolean;
  data_note: string | null;
  nav_date: string | null;
  latest_nav: number | null;
  latest_cumulative_nav: number | null;
  nav_basis: string;
  is_custom?: boolean;
  metrics: FundMetrics;
  nav_series: FundNavPoint[];
}

export interface FundsOverview {
  funds: FundItem[];
  categories: string[];
  summary: {
    count: number;
    sample_count: number;
    avg_return_1y: number;
    avg_fee_rate: number;
    avg_rating: number;
  };
  source: string;
  source_label: string;
  is_demo: boolean;
  mixed: boolean;
  real_count: number;
  demo_count: number;
  stale_count: number;
  data_as_of: string | null;
  my_fund_codes: string[];
  updated_at: string;
  disclaimer: string;
}

export interface FundSearchItem {
  code: string;
  symbol: string;
  name: string;
  type: string | null;
  company: string | null;
  manager: string | null;
  nav: number | null;
  nav_date: string | null;
  is_catalog: boolean;
  is_custom: boolean;
  is_etf: boolean;
  source: string;
  is_demo: boolean;
}

export interface FundSearchResponse {
  q: string;
  items: FundSearchItem[];
  remote_available: boolean;
  source: string;
  source_label: string;
  is_demo: boolean;
  note: string;
}

export interface FundMyResponse {
  added?: boolean;
  removed?: boolean;
  code: string;
  name?: string;
  category?: string;
  is_demo?: boolean;
  note?: string;
}

export interface EtfProfileInfo {
  full_name: string | null;
  short_name: string | null;
  fund_type: string | null;
  issue_date: string | null;
  inception_date: string | null;
  inception_scale: string | null;
  aum: number | null;
  aum_date: string | null;
  shares: number | null;
  shares_date: string | null;
  company: string | null;
  custodian: string | null;
  managers: string[];
  dividend: string | null;
  tracking_target: string | null;
  benchmark: string | null;
  objective: string | null;
  index_symbol: string | null;
  index_name: string | null;
}

export interface EtfFees {
  management_fee: number | null;
  custody_fee: number | null;
  sales_service_fee: number | null;
  subscription_fee_max: number | null;
  redemption_fee_max: number | null;
  source: string | null;
  source_label: string | null;
  note: string;
}

export interface EtfPremium {
  price: number | null;
  iopv: number | null;
  premium_rate: number | null;
  latest_nav: number | null;
  nav_date: string | null;
  basis: 'iopv' | 'nav' | null;
  basis_label: string | null;
  frequency: string | null;
  as_of: string | null;
  source: string | null;
  source_label: string | null;
  stale: boolean;
  note: string;
}

export interface EtfTrackingWindow {
  key: string;
  label: string;
  start: string;
  end: string;
  trading_days: number;
  tracking_error: number | null;
  tracking_difference: number | null;
  fund_return: number | null;
  index_return: number | null;
  daily_diff_mean: number | null;
}

export interface EtfTracking {
  available: boolean;
  index_symbol: string | null;
  index_name: string | null;
  target: string | null;
  windows: EtfTrackingWindow[];
  reason: string | null;
  method: string;
  caveats: string[];
  source: string | null;
  source_label: string | null;
  is_demo: boolean;
  stale: boolean;
}

export interface EtfHoldingItem {
  rank: number;
  code: string | null;
  name: string;
  weight_pct: number | null;
  shares_wan: number | null;
  market_value_wan: number | null;
}

export interface EtfHoldings {
  kind: string | null;
  report_date: string | null;
  period_label: string | null;
  items: EtfHoldingItem[];
  top10_weight_pct: number | null;
  source: string | null;
  source_label: string | null;
  is_demo: boolean;
  note: string;
}

export interface EtfProfileResponse {
  symbol: string;
  code: string;
  name: string;
  exchange: string | null;
  asset_class: string | null;
  source: string;
  source_label: string;
  is_demo: boolean;
  stale: boolean;
  data_note: string | null;
  notes: string[];
  updated_at: string;
  trade_date: string;
  profile: EtfProfileInfo;
  fees: EtfFees;
  premium: EtfPremium;
  tracking: EtfTracking;
  holdings: EtfHoldings;
  caveats: string[];
  disclaimer: string;
}

export interface FundResearchSummary {
  symbol: string;
  code: string;
  name: string;
  category: string;
  company: string | null;
  benchmark: string | null;
  risk: string | null;
  description: string | null;
  managers: string[];
  aum: number | null;
  aum_date: string | null;
  fee_rate: number | null;
  custody_fee: number | null;
  sales_service_fee: number | null;
  rating: number | null;
  rating_note: string;
  is_demo: boolean;
  stale: boolean;
  data_note: string | null;
  nav_date: string | null;
  latest_nav: number | null;
  latest_cumulative_nav: number | null;
  return_1m: number | null;
  return_3m: number | null;
  return_6m: number | null;
  return_1y: number | null;
  return_3y_annualized: number | null;
  annualized_vol: number | null;
  max_drawdown: number | null;
  sharpe: number | null;
  calmar: number | null;
}

export interface FundRiskStats {
  return_3y_annualized: number | null;
  annualized_vol: number | null;
  sharpe: number | null;
  sortino: number | null;
  max_drawdown: number | null;
  calmar: number | null;
  positive_day_ratio: number | null;
  best_day: number | null;
  worst_day: number | null;
  trading_days: number;
  start: string | null;
  end: string | null;
  risk_free_rate: number;
  basis: string;
  is_demo: boolean;
  stale: boolean;
}

export interface FundRatingExplanation {
  rating: number | null;
  rating_note: string;
  not_official: boolean;
  method: string;
  sample_rank: number | null;
  sample_size: number;
  sample_percentile: number | null;
  peer_group: string;
  peer_rank: number | null;
  peer_total: number | null;
  explanation: string;
  missing_for_official: string[];
}

export interface FundStyleBoxHolding {
  code: string | null;
  name: string;
  weight_pct: number | null;
  symbol: string | null;
  market_cap_yi: number | null;
  pe: number | null;
  pb: number | null;
  matched: boolean;
}

export interface FundStyleBox {
  available: boolean;
  size: string | null;
  style: string | null;
  size_key: 'large' | 'mid' | 'small' | null;
  style_key: 'value' | 'blend' | 'growth' | null;
  metrics: {
    top10_weight_pct?: number;
    matched_holdings?: number;
    matched_weight_pct?: number;
    weighted_median_market_cap_yi?: number | null;
    weighted_median_pe?: number | null;
    weighted_median_pb?: number | null;
  };
  holdings_preview: FundStyleBoxHolding[];
  report_date: string | null;
  fund_type: string | null;
  method: string;
  thresholds: Record<string, number>;
  caveats: string[];
  not_official: boolean;
  is_demo: boolean;
  stale: boolean;
  reason: string | null;
}

export interface FundManagerProfileItem {
  name: string;
  work_time: string | null;
  fund_size: string | null;
  profit_categories: string[];
  profit_values: (number | null)[];
  profit_date: string | null;
}

export interface FundManagerProfilesBlock {
  available: boolean;
  items: FundManagerProfileItem[];
  source: string | null;
  source_label: string | null;
  is_demo: boolean;
  stale: boolean;
  reason: string | null;
  note: string;
}

export interface FundManagerHistoryItem {
  start_date: string;
  end_date: string | null;
  is_current: boolean;
  managers: string[];
  tenure_text: string | null;
  return_pct: number | null;
}

export interface FundManagerHistoryBlock {
  available: boolean;
  items: FundManagerHistoryItem[];
  source: string | null;
  source_label: string | null;
  is_demo: boolean;
  stale: boolean;
  reason: string | null;
  caveats: string[];
}

export interface FundScaleHistoryItem {
  date: string;
  aum_yi: number | null;
  mom: string | null;
}

export interface FundScaleHistoryBlock {
  available: boolean;
  items: FundScaleHistoryItem[];
  source: string | null;
  source_label: string | null;
  is_demo: boolean;
  stale: boolean;
  reason: string | null;
  note: string;
}

export interface FundPeerRank {
  rank: number;
  total: number;
}

export interface FundPeerRow {
  symbol: string;
  code: string;
  name: string;
  is_demo: boolean;
  stale: boolean;
  managers: string[];
  aum: number | null;
  aum_date: string | null;
  fee_rate: number | null;
  custody_fee: number | null;
  sales_service_fee: number | null;
  rating: number | null;
  rating_note: string;
  return_1m: number | null;
  return_3m: number | null;
  return_6m: number | null;
  return_1y: number | null;
  return_3y_annualized: number | null;
  annualized_vol: number | null;
  max_drawdown: number | null;
  sharpe: number | null;
  calmar: number | null;
  selected: boolean;
  ranks: Record<string, FundPeerRank>;
}

export interface FundPeers {
  group: string;
  label: string;
  size: number;
  rows: FundPeerRow[];
  note: string;
}

export interface FundResearchResponse {
  symbol: string;
  code: string;
  name: string;
  category: string;
  source: string;
  source_label: string;
  is_demo: boolean;
  stale: boolean;
  data_as_of: string | null;
  updated_at: string;
  fund: FundResearchSummary;
  risk_stats: FundRiskStats;
  rating_explanation: FundRatingExplanation;
  style_box: FundStyleBox;
  manager_profiles: FundManagerProfilesBlock;
  manager_history: FundManagerHistoryBlock;
  scale_history: FundScaleHistoryBlock;
  peers: FundPeers;
  data_notes: string[];
  caveats: string[];
  disclaimer: string;
}

export interface FundCompareItem {
  fund: FundResearchSummary;
  risk_stats: FundRiskStats;
  rating_explanation: FundRatingExplanation;
  style_box: FundStyleBox;
  manager_profiles: FundManagerProfilesBlock;
  manager_history: FundManagerHistoryBlock;
  scale_history: FundScaleHistoryBlock;
  is_demo: boolean;
  stale: boolean;
}

export interface FundCompareResponse {
  codes: string[];
  items: FundCompareItem[];
  generated_at: string;
  is_demo: boolean;
  stale: boolean;
  caveats: string[];
  disclaimer: string;
}

export interface LabMetric {
  symbol: string;
  name: string;
  type: InstrumentType;
  source: string;
  is_demo: boolean;
  total_return: number;
  annualized_return: number;
  annualized_vol: number;
  max_drawdown: number;
  sharpe: number | null;
  calmar: number | null;
  best_day: number;
  worst_day: number;
}

export interface LabCompareResponse {
  range: string;
  start: string;
  end: string;
  trading_days: number;
  dates: string[];
  series: Record<string, number[]>;
  drawdowns: Record<string, number[]>;
  metrics: LabMetric[];
  correlation: {
    symbols: string[];
    matrix: number[][];
  };
  sources: Record<string, string>;
  source_labels: Record<string, string>;
  is_demo: boolean;
  risk_free_rate: number;
  generated_at: string;
  notes: string[];
}

export interface DrawdownEpisode {
  peak_date: string;
  trough_date: string;
  recovery_date: string | null;
  drawdown: number;
  decline_pct: number;
  peak_to_trough_days: number;
  trough_to_recovery_days: number | null;
  total_days: number;
  recovered: boolean;
}

export interface LabAttributionMetric extends LabMetric {
  sortino: number | null;
  beta: number | null;
  alpha_daily: number | null;
  alpha_annual: number | null;
  alpha_t: number | null;
  alpha_p_approx: number | null;
  alpha_significant: boolean;
  beta_t: number | null;
  r_squared: number | null;
  correlation: number | null;
  residual_vol_annual: number | null;
  tracking_error: number | null;
  information_ratio: number | null;
  active_return_annual: number | null;
  up_capture: number | null;
  down_capture: number | null;
  source_label?: string;
}

export interface LabAttributionResponse {
  range: string;
  start: string;
  end: string;
  trading_days: number;
  dates: string[];
  benchmark: {
    symbol: string;
    name: string;
    type: InstrumentType;
    source: string;
    source_label: string;
    is_demo: boolean;
    total_return: number;
    annualized_return: number;
    annualized_vol: number;
    max_drawdown: number;
    sharpe: number | null;
  };
  series: Record<string, number[]>;
  benchmark_series: number[];
  drawdowns: Record<string, number[]>;
  benchmark_drawdown: number[];
  metrics: LabAttributionMetric[];
  rolling: {
    window: number;
    dates: string[];
    available: boolean;
    beta: Record<string, Array<number | null>>;
    alpha_annual: Record<string, Array<number | null>>;
    volatility: Record<string, Array<number | null>>;
    sharpe: Record<string, Array<number | null>>;
    correlation: Record<string, Array<number | null>>;
  };
  drawdown_episodes: Record<string, DrawdownEpisode[]>;
  annual_returns: {
    years: string[];
    benchmark: Array<number | null>;
    by_symbol: Record<string, Array<{
      year: string;
      return: number | null;
      benchmark_return: number | null;
      excess_return: number | null;
    }>>;
  };
  monthly_returns: {
    months: string[];
    benchmark: Array<number | null>;
    by_symbol: Record<string, Array<number | null>>;
  };
  sources: Record<string, string>;
  source_labels: Record<string, string>;
  is_demo: boolean;
  risk_free_rate: number;
  price_adjust: string;
  model: string;
  generated_at: string;
  notes: string[];
}

export interface FactorDefinition {
  id: string;
  name: string;
  category: string;
  lookback: number;
  formula: string;
  summary: string;
  caveats: string[];
  data_needed: string;
  requires_financials?: boolean;
}

export interface FinancialDatasetMeta {
  dataset_id: string;
  panel_dataset_id?: string;
  universe: string;
  universe_label?: string;
  data_start?: string;
  data_end?: string;
  quarters?: string[];
  symbols_total?: number;
  symbols_covered?: number;
  rows?: number;
  skipped_count?: number;
  source?: string;
  source_label?: string;
  is_demo?: boolean;
  built_at?: string;
  caveats?: string[];
}

export interface FinancialDatasetStatus {
  universe: string;
  state: 'idle' | 'building' | 'ready' | 'error';
  progress: number;
  total: number;
  message: string;
  meta: FinancialDatasetMeta | null;
  started_at?: string;
}

export interface ResearchDatasetMeta {
  dataset_id: string;
  universe: string;
  universe_label: string;
  index: string | null;
  years: number;
  start: string;
  end: string;
  trade_days: number;
  requested_size: number;
  actual_size: number;
  full_union_size: number;
  size_basis: string;
  skipped_count: number;
  snapshot_step_days: number;
  price_adjust: string;
  source: string;
  source_label: string;
  is_demo: boolean;
  built_at: string;
  caveats: string[];
  snapshots?: Array<{ date: string; count: number }>;
}

export interface ResearchUniverseInfo {
  id: string;
  label: string;
  index: string | null;
  sample_size: number | null;
  description: string;
  estimated_stocks: number;
  demo_only: boolean;
  built: boolean;
  meta: ResearchDatasetMeta | null;
}

export interface FactorLabOverview {
  factors: FactorDefinition[];
  universes: ResearchUniverseInfo[];
  demo_mode: boolean;
  rebalance_options: number[];
  neutralize_options?: Array<{ value: string[]; label: string }>;
  methodology: string[];
  notes: string[];
}

export interface ResearchDatasetStatus {
  universe: string;
  state: 'idle' | 'building' | 'ready' | 'error';
  progress: number;
  total: number;
  message: string;
  meta: ResearchDatasetMeta | null;
  started_at?: string;
}

export interface FactorPeriodMetrics {
  periods: number;
  total_return: number | null;
  annualized_return: number | null;
  annualized_vol: number | null;
  sharpe: number | null;
  max_drawdown: number | null;
  win_rate: number | null;
}

export interface FactorGroupResult {
  group: number;
  label: string;
  series: number[];
  metrics: FactorPeriodMetrics;
}

export interface FactorTestPeriod {
  signal_date: string;
  entry_date: string;
  exit_date: string;
  n: number;
  rank_ic: number | null;
  top_return_gross: number;
  top_return_net: number;
  bottom_return_gross: number;
  bottom_return_net: number;
  long_short_gross: number;
  long_short_net: number;
  top_turnover: number;
  long_short_turnover: number;
}

export interface FactorCorrelationResponse {
  universe: string;
  factors: Array<{
    id: string;
    name: string;
    category: string;
    requires_financials: boolean;
  }>;
  matrix: Array<Array<number | null>>;
  pairs: Array<{
    a: string;
    a_name: string;
    b: string;
    b_name: string;
    corr: number | null;
    days: number;
  }>;
  max_abs_corr: number | null;
  high_corr_pairs: Array<{
    a: string;
    a_name: string;
    b: string;
    b_name: string;
    corr: number | null;
    days: number;
  }>;
  dates_count: number;
  start: string | null;
  end: string | null;
  dataset: Record<string, unknown>;
  financials?: {
    dataset_id: string;
    source_label?: string;
    is_demo?: boolean;
    symbols_covered?: number;
    rows?: number;
    built_at?: string;
  };
  caveats: string[];
  notes: string[];
  is_demo: boolean;
  generated_at: string;
}

export interface FactorSubsetSummary {
  periods: number;
  start: string;
  end: string;
  ic_mean: number | null;
  ic_std: number | null;
  ic_t: number | null;
  ic_positive_ratio: number | null;
  top_gross_annualized: number | null;
  top_net_annualized: number | null;
  top_net_sharpe: number | null;
  top_net_max_drawdown: number | null;
  ls_gross_annualized: number | null;
  ls_net_annualized: number | null;
  ls_gross_sharpe: number | null;
  ls_net_sharpe: number | null;
  ls_net_max_drawdown: number | null;
}

export interface FactorValidationTrial {
  rebalance_days: number;
  status: 'ok' | 'skipped';
  reason: string | null;
  total_periods: number;
  score: number | null;
  is_summary: FactorSubsetSummary | null;
  oos_summary: FactorSubsetSummary | null;
}

export interface FactorWalkForwardFold {
  fold: number;
  train_end: string;
  test_start: string;
  test_end: string;
  evaluated_params: number;
  chosen_rebalance_days: number | null;
  train_score: number | null;
  train_summary: FactorSubsetSummary | null;
  oos_summary: FactorSubsetSummary | null;
  note: string | null;
}

export interface FactorValidation {
  enabled: boolean;
  grid: number[];
  oos_fraction: number;
  walk_forward_folds: number;
  holdout: {
    available: boolean;
    split_date: string;
    oos_fraction: number;
    selection_metric: string;
    grid: number[];
    trial_count: number;
    trials: FactorValidationTrial[];
    best_rebalance_days: number | null;
    is_summary: FactorSubsetSummary | null;
    oos_summary: FactorSubsetSummary | null;
    warnings: string[];
  };
  walk_forward: {
    available: boolean;
    folds: number;
    grid: number[];
    fold_details: FactorWalkForwardFold[];
    oos_aggregate:
      | (FactorSubsetSummary & {
          chosen_horizons?: number[];
          average_rebalance_days?: number;
          note?: string;
        })
      | null;
    total_attempts: number;
    message: string | null;
    warnings: string[];
  };
  warnings: string[];
  notes: string[];
}

export interface EventTypeDef {
  id: string;
  name: string;
  requires_financials: boolean;
  description: string;
}

export interface EventStudyCatalog {
  event_types: EventTypeDef[];
  windows: string[];
  max_pre: number;
  max_post: number;
  datasets: ResearchUniverseInfo[];
  demo_mode: boolean;
  notes: string[];
}

export interface EventWindowStat {
  label: string;
  start: number;
  end: number;
  n: number;
  mean: number | null;
  median: number | null;
  std: number | null;
  t_stat: number | null;
  win_rate: number | null;
  mean_car_bps?: number | null;
}

export interface EventStatsBlock {
  n: number;
  mean: number | null;
  median: number | null;
  std: number | null;
  t_stat: number | null;
  win_rate: number | null;
}

export interface EventStudyResponse {
  event: EventTypeDef;
  params: {
    universe: string;
    event_type: string;
    max_pre: number;
    max_post: number;
    windows: string[];
  };
  dataset: {
    dataset_id: string;
    universe?: string;
    universe_label?: string;
    years?: number;
    start?: string;
    end?: string;
    trade_days?: number;
    actual_size?: number;
    full_union_size?: number;
    size_basis?: string;
    snapshot_step_days?: number;
    price_adjust?: string;
    source?: string;
    source_label?: string;
    is_demo?: boolean;
    built_at?: string;
    financial_dataset_id?: string;
  };
  financials: {
    dataset_id: string;
    source_label?: string;
    is_demo?: boolean;
    symbols_covered?: number;
    rows?: number;
    built_at?: string;
    caveats?: string[];
  } | null;
  n_events: number;
  n_candidates: number;
  skipped_boundary: number;
  skipped_missing: number;
  relative_days: number[];
  windows: EventWindowStat[];
  window_map: Record<string, EventStatsBlock>;
  timeline: {
    relative_days: number[];
    mean_ar: number[];
    mean_ar_bps: number[];
    cumulative_mean_ar: number[];
    counts: number[];
  };
  by_year: Array<{ year: string; events: number; windows: Record<string, EventStatsBlock> }>;
  by_group: Array<{ group: string; events: number; windows: Record<string, EventStatsBlock> }>;
  events_sample: Array<{
    symbol: string;
    name: string;
    event_date: string;
    pub_date: string | null;
    report_type: string | null;
    yoy_ni: number | null;
    cars: Record<string, number>;
  }>;
  caveats: string[];
  notes: string[];
  is_demo: boolean;
  generated_at: string;
}

export interface StrategyLabCatalog {
  strategies: Array<{ id: string; name: string; tagline: string }>;
  etf_pool: Array<{ symbol: string; name: string; group: string }>;
  rebalance_presets: Array<{
    id: string;
    name: string;
    description: string;
    weights: Record<string, number>;
  }>;
  rebalance_options: number[];
  lookback_options: number[];
  year_options: number[];
  cost_grid: number[];
  datasets: ResearchUniverseInfo[];
  demo_mode: boolean;
  notes: string[];
}

export interface StrategyMetrics {
  periods: number;
  total_return: number | null;
  annualized_return: number | null;
  annualized_vol: number | null;
  sharpe: number | null;
  max_drawdown: number | null;
  win_rate: number | null;
}

export interface StrategyCostRow {
  cost_bps: number;
  total_return: number | null;
  annualized_return: number | null;
  annualized_vol: number | null;
  sharpe: number | null;
  max_drawdown: number | null;
  // DCA-specific extras (present only for strategy === 'dca').
  final_value?: number | null;
  profit?: number | null;
  return_on_invested?: number | null;
  irr_annualized?: number | null;
  cost_total?: number | null;
  lump_sum_annualized?: number | null;
  // Grid-specific extras.
  win_rate?: number | null;
  trade_count?: number;
}

export interface StrategyPeriodRow {
  rebalance_date: string;
  entry_date: string;
  exit_date: string;
  gross_return: number;
  net_return: number;
  turnover: number;
  n_holdings?: number;
  rank_ic?: number | null;
  benchmark_return?: number | null;
  holdings?: Array<{ symbol: string; name: string; score: number }>;
  cash?: boolean;
  weights?: Record<string, number>;
  asset_returns?: Record<string, number>;
  // DCA purchase fields (present only when strategy === 'dca').
  price?: number;
  amount?: number;
  fee?: number;
  units?: number;
  cumulative_units?: number;
  cumulative_invested?: number;
  asset_return_to_end?: number;
  // Grid trade fields (present only when strategy === 'grid').
  side?: 'buy' | 'sell';
  units_after?: number;
  cash_after?: number;
  band_before?: number;
  band_after?: number;
  notional?: number;
}

export interface StrategyGridSummary {
  symbol: string;
  name: string;
  reference_price: number;
  step_pct: number;
  levels: number;
  base_fraction: number;
  upper_bound: number;
  lower_bound: number;
  trade_count: number;
  buy_count: number;
  sell_count: number;
  final_units: number;
  final_cash: number;
  final_position_pct: number;
  total_traded_notional: number;
  total_fees: number;
  out_of_range_high_days: number;
  out_of_range_low_days: number;
  span_years: number;
}

export interface StrategyGridTrade {
  date: string;
  side: 'buy' | 'sell';
  price: number;
  units: number;
  notional: number;
  fee: number;
  units_after: number;
  cash_after: number;
  band_before: number;
  band_after: number;
}

export interface StrategyDcaMetrics {
  invested: number;
  buy_count: number;
  final_value: number;
  profit: number;
  return_on_invested: number | null;
  irr_annualized: number | null;
  cost_total: number;
  zero_cost_final_value: number;
  zero_cost_irr_annualized: number | null;
  span_years: number;
  underlying_total_return: number | null;
  underlying_annualized_return: number | null;
  underlying_max_drawdown: number | null;
  lump_sum_final_value: number;
  lump_sum_profit: number;
  lump_sum_return_on_invested: number | null;
  lump_sum_annualized: number | null;
}

export interface StrategyDcaPoint {
  date: string;
  market_value: number;
  invested: number;
  profit: number;
}

export interface StrategyValidation {
  available: boolean;
  message?: string;
  method?: string;
  grid?: {
    lookbacks?: number[];
    hold_top?: number[];
    total_combos?: number;
    tested_combos?: number;
    rebalance_days?: number;
  };
  folds?: number;
  initial_train_periods?: number;
  total_attempts?: number;
  selection_metric?: string;
  oos_summary?: {
    periods: number;
    total_return: number | null;
    annualized_return: number | null;
    annualized_vol: number | null;
    sharpe: number | null;
    max_drawdown: number | null;
    win_rate: number | null;
    gross_annualized_return: number | null;
    cost_drag_total: number;
    benchmark_annualized_return: number | null;
    benchmark_total_return: number | null;
    benchmark_max_drawdown: number | null;
    benchmark_sharpe: number | null;
    excess_annualized: number | null;
  };
  full_sample_best?: {
    lookback: number;
    hold_top: number;
    full_annualized_return: number | null;
    full_sharpe: number | null;
    oos_annualized_return: number | null;
    oos_total_return: number | null;
    oos_sharpe: number | null;
    oos_periods: number;
  } | null;
  grid_results?: Array<{
    lookback: number;
    hold_top: number;
    periods: number;
    annualized_return: number | null;
    total_return: number | null;
    annualized_vol: number | null;
    sharpe: number | null;
    max_drawdown: number | null;
    average_turnover: number;
    is_full_sample_best: boolean;
  }>;
  fold_details?: Array<{
    fold: number;
    test_start: string;
    test_end: string;
    train_periods: number;
    periods: number;
    chosen_lookback: number | null;
    chosen_hold_top: number | null;
    train_annualized_return: number | null;
    train_score: number | null;
    oos_metrics: StrategyMetrics | null;
    oos_benchmark_metrics: StrategyMetrics | null;
    note: string;
  }>;
  equity_dates?: string[];
  equity?: number[];
  benchmark_equity?: number[];
  drawdown?: number[];
  benchmark_drawdown?: number[];
  skipped_combos?: Array<{ lookback: number; hold_top: number; reason: string }>;
  warnings?: string[];
  notes?: string[];
}

export interface StrategyRunResponse {
  strategy: { id: string; name: string; tagline: string };
  params: {
    universe?: string;
    factor?: string;
    rebalance_days: number;
    groups?: number;
    cost_bps: number;
    risk_free_rate?: number;
    years?: number;
    etfs?: string[];
    lookback?: number;
    hold_top?: number;
    benchmark?: string;
    preset?: string;
    preset_name?: string;
    weights?: Record<string, number>;
    dca_symbol?: string;
    dca_symbol_name?: string;
    grid_symbol?: string;
    grid_symbol_name?: string;
    grid_step_pct?: number;
    grid_levels?: number;
    base_fraction?: number;
    grid_interval?: number;
  };
  start: string;
  end: string;
  n_periods: number;
  dates: string[];
  equity: number[];
  benchmark_equity: number[];
  benchmark_label: string;
  drawdown: number[];
  benchmark_drawdown: number[];
  metrics: StrategyMetrics;
  benchmark_metrics: StrategyMetrics;
  gross_annualized_return: number | null;
  average_turnover: number;
  cost_drag_total: number;
  excess_annualized: number | null;
  cost_sensitivity: { grid: number[]; base_cost_bps: number; rows: StrategyCostRow[] };
  periods: StrategyPeriodRow[];
  factor_info?: {
    id: string;
    name: string;
    formula: string;
    ic_mean: number | null;
    ic_t: number | null;
    turnover_average: number | null;
  };
  preset_info?: { id: string; name: string; description: string; weights: Record<string, number> };
  data: {
    source: string;
    source_label: string;
    is_demo: boolean;
    price_adjust: string;
    data_version: string;
    dataset?: Record<string, unknown>;
    sources?: Record<string, string>;
    source_labels?: Record<string, string>;
    caveats: string[];
  };
  is_demo: boolean;
  generated_at: string;
  notes: string[];
  caveats: string[];
  validation?: StrategyValidation | null;
  dca?: StrategyDcaMetrics;
  dca_points?: StrategyDcaPoint[];
  grid?: StrategyGridSummary;
  grid_trades?: StrategyGridTrade[];
}

export interface ExperimentSummaryItem {
  id: string;
  kind: 'factor' | 'attribution' | 'strategy' | 'event';
  title: string;
  created_at: string;
  note: string;
  data_version: string;
  data_source: string;
  is_demo: boolean;
  summary: Record<string, unknown>;
}

export interface ExperimentListResponse {
  items: ExperimentSummaryItem[];
  total: number;
  root: string;
}

export interface ExperimentRecord extends ExperimentSummaryItem {
  request: Record<string, unknown>;
  result:
    | FactorTestResponse
    | LabAttributionResponse
    | StrategyRunResponse
    | Record<string, unknown>;
  markdown?: string;
}

export interface ExperimentSaveResponse {
  id: string;
  kind: 'factor' | 'attribution' | 'strategy';
  title: string;
  created_at: string;
  summary: Record<string, unknown>;
  markdown_available: boolean;
}

export interface FactorTestResponse {
  factor: FactorDefinition & {
    neutralize?: string[];
    neutralize_label?: string | null;
  };
  params: {
    rebalance_days: number;
    groups: number;
    cost_bps: number;
    risk_free_rate: number;
    neutralize?: string[];
    weights?: number[] | null;
    weight_mode?: string | null;
    ic_lookback_periods?: number;
    orthogonalize?: boolean;
  };
  dataset: {
    dataset_id: string;
    universe: string;
    universe_label: string;
    years: number;
    start: string;
    end: string;
    trade_days: number;
    actual_size: number;
    full_union_size: number;
    size_basis: string;
    snapshot_step_days: number;
    price_adjust: string;
    source: string;
    source_label: string;
    is_demo: boolean;
    built_at: string;
  };
  trading_days: number;
  n_periods: number;
  ic: {
    mean: number | null;
    std: number | null;
    icir: number | null;
    t_stat: number | null;
    positive_ratio: number | null;
    n_periods: number;
    icir_formula: string;
  };
  groups: {
    dates: string[];
    list: FactorGroupResult[];
  };
  long_short: {
    dates: string[];
    gross: number[];
    net: number[];
    top_net: number[];
    bottom_net: number[];
    metrics_gross: FactorPeriodMetrics;
    metrics_net: FactorPeriodMetrics;
    metrics_top_net: FactorPeriodMetrics;
  };
  turnover: {
    average_top: number | null;
    average_long_short: number | null;
    periods: Array<{ date: string; top_turnover: number; long_short_turnover: number }>;
  };
  by_year: Array<{
    year: string;
    periods: number;
    ic_mean: number | null;
    ic_positive_ratio: number | null;
    top_return_gross: number;
    top_return_net: number;
    long_short_gross: number;
    long_short_net: number;
  }>;
  periods: FactorTestPeriod[];
  dataset_caveats: string[];
  caveats: string[];
  is_demo: boolean;
  generated_at: string;
  validation?: FactorValidation | null;
  composite?: {
    components: Array<{ id: string; name: string; weight: number }>;
    raw_weights?: number[];
    weights_mode: 'equal' | 'custom' | 'ic' | string;
    normalization: string;
    orthogonalize?: boolean;
    orthogonalize_order?: string[];
    weights_history?: Array<{
      signal_date: string;
      weights: Array<{ id: string; weight: number }>;
      ic_counts: Record<string, number>;
      fallback: string | null;
    }>;
    ic_lookback_periods?: number | null;
    min_ic_periods?: number | null;
    weight_note?: string | null;
    min_factors: number;
    missing_policy: string;
  };
  financials?: {
    dataset_id: string;
    source_label: string;
    is_demo: boolean;
    symbols_covered: number;
    rows: number;
    built_at: string;
    caveats: string[];
  };
}

export interface BacktestMetrics {
  total_return: number;
  annualized_return: number;
  annualized_vol: number;
  max_drawdown: number;
  sharpe: number | null;
  calmar: number | null;
  best_day: number;
  worst_day: number;
  final_equity: number;
  total_pnl: number;
  trade_count: number;
  round_trips?: number;
  win_rate?: number | null;
  avg_trade_return?: number | null;
  total_fees: number;
  exposure: number;
  blocked_count?: number;
  shares_at_end?: number;
  position_at_end?: boolean;
}

export interface BacktestTrade {
  date: string;
  side: 'buy' | 'sell';
  price: number;
  shares: number;
  amount: number;
  commission: number;
  stamp_duty: number;
  fee_total: number;
  pnl: number | null;
  return_ratio: number | null;
  holding_days: number | null;
  reason: string;
}

export interface BacktestBlockedTrade {
  date: string;
  side: 'buy' | 'sell';
  price: number;
  reason: string;
}

export interface BacktestRun {
  label: string;
  execution: string;
  equity: number[];
  drawdown: number[];
  trades: BacktestTrade[];
  blocked_trades: BacktestBlockedTrade[];
  metrics: BacktestMetrics;
}

export interface BacktestBenchmark {
  label: string;
  equity: number[];
  drawdown: number[];
  metrics: BacktestMetrics;
}

export interface BacktestResponse {
  strategy: {
    id: string;
    name: string;
    description: string;
  };
  symbol: string;
  name: string;
  type: InstrumentType;
  range: string;
  start: string;
  end: string;
  bars_count: number;
  source: string;
  source_label: string;
  is_demo: boolean;
  params: {
    fast_window: number;
    slow_window: number;
    initial_capital: number;
    commission_rate: number;
    stamp_duty_rate: number;
    slippage_rate: number;
    respect_price_limits: boolean;
    include_mistake_comparison: boolean;
    risk_free_rate: number;
    lot_size: number;
  };
  dates: string[];
  correct: BacktestRun;
  benchmark: BacktestBenchmark;
  mistake: BacktestRun | null;
  notes: string[];
  generated_at: string;
}

export interface DocMeta {
  slug: string;
  title: string;
  summary: string;
  category: string;
  order: number;
  read_minutes: number;
}

export interface DocItem extends DocMeta {
  content: string;
}

export interface ProviderStatus {
  name: string;
  label: string;
  state: 'ok' | 'error' | 'unknown' | string;
  note: string;
  last_error: string | null;
  last_checked: string | null;
  last_success: string | null;
  latency_ms: number | null;
  success_count: number;
  error_count: number;
}

export interface SystemStatus {
  app: {
    name: string;
    version: string;
  };
  runtime: {
    python: string;
    platform: string;
    mode: 'auto' | 'demo' | string;
    force_demo: boolean;
    history_start: string;
    cache_ttl_hours: number;
  };
  providers: ProviderStatus[];
  data_dir: string;
  docs_dir: string;
  cache: {
    files: number;
    size_mb: number;
    latest_updated: string | null;
  };
  docs_count: number;
  watchlist_count: number;
  trading_calendar?: {
    available: boolean;
    source: string;
    start_date: string;
    end_date: string;
    last_trade_date: string;
    fetched_at: string;
    status?: string;
    days_remaining?: number | null;
    refresh_needed?: boolean;
    warning?: string | null;
    refresh_command?: string;
    provisional_years?: number[];
    provisional_source?: string;
  };
  source_policy: string;
  read_only: boolean;
  updated_at: string;
}

export type DailyReviewSectionStatus = 'ok' | 'partial' | 'placeholder' | 'unavailable';

export interface DailyReviewSection {
  key: string;
  title: string;
  status: DailyReviewSectionStatus | string;
  markdown: string;
  items?: unknown;
  note?: string;
  source?: string;
  source_label?: string;
  is_demo?: boolean;
  stale?: boolean;
  as_of?: string;
  trade_date?: string;
}

export interface DailyReviewMeta {
  generated_at?: string;
  as_of?: string;
  trade_date?: string;
  snapshot_trade_date?: string;
  source?: string;
  source_label?: string;
  is_demo?: boolean;
  stale?: boolean;
  sources?: string[];
  market_status?: string;
  is_trading?: boolean;
  [key: string]: unknown;
}

export interface DailyReviewDraft {
  date: string;
  generated_at: string;
  trade_date: string;
  snapshot_trade_date: string;
  market_status: MarketStatus;
  sections: Record<string, DailyReviewSection>;
  markdown: string;
  auto_markdown: string;
  data_meta: DailyReviewMeta;
  caveats: string[];
  is_demo: boolean;
  stale: boolean;
  as_of: string;
  source: string;
  source_label: string;
}

export interface DailyReviewSummary {
  date: string;
  title: string;
  saved_at: string;
  is_demo: boolean;
  source_label?: string;
  has_notes: boolean;
  bytes?: number;
}

export interface DailyReviewListResponse {
  items: DailyReviewSummary[];
  total: number;
  root: string;
}

export interface DailyReviewRecord {
  date: string;
  title?: string;
  saved_at: string;
  markdown: string;
  auto_markdown: string;
  my_notes: string;
  sections: Record<string, DailyReviewSection>;
  data_meta: DailyReviewMeta;
  caveats: string[];
  is_demo: boolean;
  stale?: boolean;
  trade_date?: string;
  source?: string;
  source_label?: string;
}

export interface DailyReviewSaveResponse {
  ok: boolean;
  date: string;
  path: string;
  json_path?: string;
  saved_at: string;
  is_demo: boolean;
  source_label?: string;
  bytes?: number;
}

export interface AlertScope {
  type: 'symbol' | 'watchlist' | string;
  symbols: string[];
  groups: string[];
}

export interface AlertRule {
  id: string;
  name: string;
  enabled: boolean;
  scope: AlertScope;
  type: string;
  params: { value?: number; [key: string]: unknown };
  cooldown_minutes: number;
  note: string;
  created_at: string;
  updated_at: string;
  last_triggered_at: string | null;
  last_triggered_day: string | null;
}

export interface AlertRuleTypeDef {
  type: string;
  label: string;
  field: string;
  param_label: string | null;
  unit: string;
  min: number | null;
  max: number | null;
  step: number | null;
  needs_value: boolean;
  description: string;
}

export interface AlertSettings {
  desktop_notify: boolean;
  poll_seconds?: number;
}

export interface AlertRulesResponse {
  rules: AlertRule[];
  settings: AlertSettings;
  rule_types: AlertRuleTypeDef[];
  updated_at: string;
  note: string;
}

export interface AlertLogEntry {
  id: string;
  rule_id: string;
  rule_name: string;
  rule_type: string;
  symbol: string;
  name: string;
  triggered_at: string;
  reason: string;
  snapshot: Record<string, unknown>;
  source: string;
  source_label: string;
  is_demo: boolean;
  stale: boolean;
  data_time: string;
  trade_date: string;
  read: boolean;
}

export interface AlertLogResponse {
  items: AlertLogEntry[];
  total: number;
  all_total: number;
  limit: number;
  rule_id: string | null;
  unread_count: number;
  today_trigger_count: number;
  updated_at: string;
  note: string;
}

export interface AlertSkippedItem {
  rule_id: string;
  rule_name: string;
  symbol: string;
  name?: string;
  reason: string;
}

export interface AlertEvaluateResponse {
  evaluated_at: string;
  market_status: MarketStatus;
  trade_date: string;
  rules_total: number;
  rules_enabled: number;
  evaluated_rules: number;
  triggers: AlertLogEntry[];
  suppressed_cooldown: number;
  skipped: AlertSkippedItem[];
  notes: string[];
  data_meta: {
    source?: string;
    source_label?: string;
    is_demo?: boolean;
    stale?: boolean;
    as_of?: string;
    trade_date?: string;
    market_status?: string;
    is_trading?: boolean;
    [key: string]: unknown;
  };
  unread_count: number;
  today_trigger_count: number;
  log_total: number;
  source: string;
  source_label: string;
  is_demo: boolean;
  stale: boolean;
  as_of: string;
}

export interface AlertStatus {
  unread_count: number;
  today_trigger_count: number;
  total_rules: number;
  enabled_rules: number;
  desktop_notify: boolean;
  market_status: MarketStatus;
  updated_at: string;
}

export interface AlertRuleSaveResponse {
  ok: boolean;
  rule: AlertRule;
}

export interface AlertDeleteResponse {
  ok: boolean;
  id: string;
  deleted: boolean;
}

export interface AlertSettingsResponse {
  ok: boolean;
  settings: AlertSettings;
}

export interface ScreenerField {
  key: string;
  label: string;
  unit: string;
  precision: number;
  needs_extra: boolean;
  available: boolean;
  note: string;
}

export interface ScreenerOp {
  key: string;
  label: string;
  needs_value2: boolean;
}

export interface ScreenerPoolTypeDef {
  type: string;
  label: string;
  available: boolean;
  note: string;
}

export interface ScreenerMetaResponse {
  fields: ScreenerField[];
  ops: ScreenerOp[];
  pools: ScreenerPoolTypeDef[];
  limits: {
    max_pool: number;
    max_conditions: number;
    default_limit: number;
    max_limit: number;
    max_presets: number;
  };
  note: string;
}

export interface ScreenerPoolSpec {
  type: 'watchlist' | 'watchlist_group' | 'custom' | string;
  group?: string;
  sector_code?: string;
}

export interface ScreenerCondition {
  field: string;
  op: string;
  value: number;
  value2?: number | null;
}

export interface ScreenerSort {
  field: string;
  order: 'asc' | 'desc';
}

export interface ScreenerPoolItem {
  symbol: string;
  code?: string;
  name: string;
  type?: string;
  exchange?: string;
  asset_class?: string;
  currency?: string;
}

export interface ScreenerPoolResponse {
  symbols: string[];
  items: ScreenerPoolItem[];
  updated_at: string;
  max: number;
  limit?: number;
  note: string;
  ok?: boolean;
  skipped?: { symbol: string; reason: string }[];
}

export interface ScreenerHitReason {
  field: string;
  label: string;
  op: string;
  value: number;
  value2: number | null;
  actual: number;
  text: string;
}

export interface ScreenerResultItem {
  symbol: string;
  code: string;
  name: string;
  type: string;
  exchange: string;
  asset_class: string;
  currency: string;
  group: string;
  note: string;
  tags: string[];
  price: number | null;
  pct_chg: number | null;
  fields: Record<string, number>;
  hit_reasons: ScreenerHitReason[];
  trade_date: string | null;
  source: string;
  source_label: string;
  is_demo: boolean;
  stale: boolean;
}

export interface ScreenerSkipped {
  symbol: string;
  name?: string;
  field?: string;
  reason: string;
}

export interface ScreenerRunResponse {
  generated_at: string;
  pool: ScreenerPoolSpec;
  pool_label: string;
  conditions: ScreenerCondition[];
  sort: ScreenerSort;
  limit: number;
  candidate_count: number;
  evaluated_count: number;
  matched_count: number;
  skipped: ScreenerSkipped[];
  items: ScreenerResultItem[];
  coverage_note: string;
  caveats: string[];
  data_meta: {
    source?: string;
    source_label?: string;
    is_demo?: boolean;
    stale?: boolean;
    as_of?: string;
    trade_date?: string;
    pool_type?: string;
    pool_label?: string;
    coverage_note?: string;
    candidate_count?: number;
    evaluated_count?: number;
    matched_count?: number;
    skipped_count?: number;
    [key: string]: unknown;
  };
  source: string;
  source_label: string;
  is_demo: boolean;
  stale: boolean;
  as_of: string;
  trade_date: string;
}

export interface ScreenerPreset {
  id: string;
  name: string;
  note: string;
  pool: ScreenerPoolSpec;
  conditions: ScreenerCondition[];
  sort: ScreenerSort;
  limit: number;
  created_at: string;
  updated_at: string;
}

export interface ScreenerPresetsResponse {
  presets: ScreenerPreset[];
  total: number;
  updated_at: string;
  max: number;
}

export interface ScreenerPresetSaveResponse {
  ok: boolean;
  preset: ScreenerPreset;
  total: number;
}

export type JournalKind = 'note' | 'trade_review' | 'decision';

export interface JournalEntry {
  id: string;
  date: string;
  kind: JournalKind | string;
  title: string;
  body: string;
  emotion: number | null;
  followed_plan: boolean | null;
  tags: string[];
  edit_count: number;
  created_at: string;
  updated_at: string;
}

export interface JournalTipEntry {
  id: string;
  date: string;
  kind: JournalKind | string;
  title: string;
}

export interface JournalTip {
  rule: string;
  title: string;
  message: string;
  basis: string;
  hit_count: number;
  entries: JournalTipEntry[];
}

export interface JournalTipRule {
  rule: string;
  label: string;
  basis: string;
}

export interface JournalListResponse {
  items: JournalEntry[];
  total: number;
  all_total: number;
  limit: number;
  kind: string | null;
  tips: JournalTip[];
  tip_rules: JournalTipRule[];
  counts: Record<string, number>;
  updated_at: string;
  note: string;
}

export interface JournalSaveResponse {
  ok: boolean;
  entry: JournalEntry;
  total: number;
}

export interface JournalDeleteResponse {
  ok: boolean;
  id: string;
  deleted: boolean;
  total: number;
}

export interface JournalExportResponse {
  ok: boolean;
  format: 'markdown' | 'json' | string;
  filename: string;
  content_type: string;
  content: string;
  count: number;
  exported_at: string;
}

export interface LearningTask {
  id: string;
  done_at: string;
}

export interface LearningQuiz {
  id: string;
  answer?: string | null;
  correct?: boolean | null;
  attempts: number;
  last_at: string;
}

export interface LearningCounts {
  tasks_done: number;
  tasks_total: number;
  quizzes_recorded: number;
  quizzes_correct: number;
  concepts_read: number;
  chapters_read: number;
}

export interface LearningProgress {
  version?: number;
  tasks: LearningTask[];
  quizzes: LearningQuiz[];
  concepts_read: string[];
  chapters_read: string[];
  updated_at: string;
  task_ids?: string[];
  counts?: LearningCounts;
  note?: string;
}

export interface LearningProgressUpdate {
  tasks?: LearningTask[] | string[];
  quizzes?: LearningQuiz[];
  concepts_read?: string[];
  chapters_read?: string[];
}

export interface BackupExportResponse {
  ok: boolean;
  filename: string;
  format: 'json' | string;
  content_type: string;
  exported_at: string;
  includes: string[];
  counts: Record<string, number>;
  size_bytes: number;
  content: string;
  note: string;
}

export interface BackupImportSkipped {
  section: string;
  item: string;
  reason: string;
}

export interface BackupImportSectionSummary {
  imported?: number | Record<string, number>;
  total?: number;
  pool_total?: number;
  presets_total?: number;
  tasks_total?: number;
}

export interface BackupImportResponse {
  ok: boolean;
  mode: 'merge' | 'replace' | string;
  imported_at: string;
  backup_exported_at?: string | null;
  applied_sections: string[];
  sections: Record<string, BackupImportSectionSummary>;
  skipped: BackupImportSkipped[];
  warnings: string[];
  counts: Record<string, number>;
  note: string;
}

export interface DiagnosticsEvent {
  time: string;
  level: string;
  category: string;
  message: string;
  detail?: string;
}

export interface DiagnosticsBundle {
  format: 'tradegame-diagnostics' | string;
  version: number;
  generated_at: string;
  app: { name: string; version: string };
  system: {
    runtime?: Record<string, unknown>;
    providers: Array<{
      name: string;
      label: string;
      state: string;
      last_error: string | null;
      success_count: number;
      error_count: number;
    }>;
    cache?: { files?: number; size_mb?: number; latest_updated?: string };
    [key: string]: unknown;
  };
  data: {
    data_dir: string;
    cache: Record<string, unknown>;
    watchlist_count: number | null;
    alerts_rules: number | null;
    alert_log_total: number | null;
    journal_total: number | null;
    learning_counts: Record<string, number>;
    screener_pool: number | null;
    screener_presets: number | null;
    directories: Record<
      string,
      { dir?: string; files?: number; size_bytes?: number; [key: string]: unknown }
    >;
    tracked_dirs_total_bytes: number;
    logs_events: number;
  };
  recent_events: DiagnosticsEvent[];
  privacy_note: string;
  read_only: boolean;
}

export interface DiagnosticsExportResponse {
  ok: boolean;
  filename: string;
  format: string;
  content_type: string;
  generated_at: string;
  size_bytes: number;
  content: string;
  summary: {
    providers: number;
    events: number;
    daily_files: number;
    experiments: number;
  };
  privacy_note: string;
}


// ---------------------------------------------------------------------------
// AI assistant / MCP (PLT-006)
// ---------------------------------------------------------------------------

export interface AiProfile {
  id: string;
  name: string;
  base_url: string;
  model: string;
  has_api_key: boolean;
  api_key_hint: string | null;
  temperature: number;
  max_tokens: number | null;
  context_window: number;
  last_models: string[];
  last_checked_at: string | null;
  last_error: string | null;
  configured: boolean;
  is_active: boolean;
}

export interface AiConfigStatus {
  tools_count: number;
  skills_count: number;
  sessions_count: number;
  last_model_error: string | null;
  last_model_ok_at: string | null;
  read_only: boolean;
}

export interface AiConfigResponse {
  version: number;
  active_profile_id: string;
  profiles: AiProfile[];
  max_steps: number;
  disabled_skills: string[];
  updated_at: string;
  defaults: { base_url: string; temperature: number; max_steps: number };
  note: string;
  status: AiConfigStatus;
}

export interface AiModelInfo {
  id: string;
  owned_by?: string | null;
}

export interface AiDiscoverResponse {
  base_url: string;
  models: AiModelInfo[];
  count: number;
  saved: boolean;
  message: string;
}

export interface AiSkillInfo {
  name: string;
  description: string;
  builtin: boolean;
  enabled: boolean;
  source: 'builtin' | 'custom' | string;
}

export interface AiSkillsResponse {
  items: AiSkillInfo[];
  builtin_count: number;
  custom_count: number;
  enabled_count: number;
  directories: { user: string };
  note: string;
}

export interface AiSkillDetail extends Omit<AiSkillInfo, 'source'> {
  body: string;
}

export interface AiSkillImportResponse {
  imported: boolean;
  name: string;
  description?: string;
  builtin: boolean;
  enabled: boolean;
  files: number;
  skills: AiSkillsResponse;
}

export interface AiSkillToggleResponse {
  name: string;
  enabled: boolean;
  skills: AiSkillsResponse;
}

export interface AiToolInfo {
  name: string;
  description: string;
  domain: string;
  risk: string;
  read_only: boolean;
  parameters: Record<string, unknown>;
}

export interface AiToolsResponse {
  items: AiToolInfo[];
  count: number;
  domains: Record<string, number>;
  read_only: boolean;
  note: string;
}

export interface AiMcpInfo {
  protocol: string;
  transport: string;
  endpoint: string;
  root_endpoint: string;
  tools_count: number;
  resources: { docs: number; skills: number; total: number };
  sample_config: { mcpServers: Record<string, { type: string; url: string }> };
  note: string;
}

export interface AiSessionSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  model: string;
  profile_id: string;
  preview: string;
}

export interface AiSessionListResponse {
  items: AiSessionSummary[];
  total: number;
}

export interface AiToolCall {
  id: string;
  type: string;
  function: { name: string; arguments: string };
}

export interface AiSource {
  tool?: string;
  tools?: string[];
  source?: string | null;
  source_label: string;
  is_demo: boolean;
  stale: boolean;
  as_of?: string | null;
}

export interface AiMessage {
  id?: string;
  role: 'user' | 'assistant' | 'tool';
  content: string;
  created_at?: string;
  tool_calls?: AiToolCall[];
  tool_call_id?: string;
  name?: string;
  sources?: AiSource[];
  meta?: Record<string, unknown> | null;
}

export interface AiSessionDetail {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  profile_id: string;
  model: string;
  messages: AiMessage[];
}
