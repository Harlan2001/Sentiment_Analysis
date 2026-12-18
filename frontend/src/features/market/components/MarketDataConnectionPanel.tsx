import { useState } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import {
  fetchCustomerMarketStatus,
  fetchMarketValidationSnapshot,
  testCustomerMarketConnection,
} from '@/api/customerMarket'
import './market-data-connection.css'

const ASSETS: Record<string, string> = {
  cn_gov_bond: '中国国债',
  credit_bond: 'AAA 中短票曲线',
  cn_treasury_futures: '国债期货价格',
  us_treasury: '美国国债',
}
const AVAILABILITY: Record<string, string> = {
  first_seen_at_retrieval: '本次实际获取（非历史可获得时间）',
  client_recorded_at: '客户记录时间',
  source_published_at: '来源发布时间',
}

export function MarketDataConnectionPanel() {
  const [showSnapshot, setShowSnapshot] = useState(false)
  const status = useQuery({
    queryKey: ['customer-market-status'],
    queryFn: fetchCustomerMarketStatus,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  })
  const snapshot = useQuery({
    queryKey: ['market-validation-snapshot'],
    queryFn: fetchMarketValidationSnapshot,
    enabled: showSnapshot,
    staleTime: Infinity,
    retry: false,
    refetchOnWindowFocus: false,
  })
  const connection = useMutation({ mutationFn: testCustomerMarketConnection })
  return (
    <aside className="market-data-connection" aria-label="客户数据接口与固定验收快照">
      <div className="market-data-connection-head">
        <div>
          <strong>客户 HTTP 数据接口（可选）</strong>
          <p>
            {status.isPending
              ? '正在检查接口配置…'
              : status.isError
                ? '接口配置状态暂不可读取，请联系管理员核对配置'
                : status.data?.message}
          </p>
          <small>市场卡片读取数据库中的既有行情；此处为可选 HTTP 来源配置。固定快照用于一次性功能验收，无需每日更新。</small>
        </div>
        <div>
          <button
            type="button"
            onClick={() => connection.mutate()}
            disabled={!status.data?.configured || connection.isPending}
          >
            {connection.isPending ? '正在测试连接…' : '测试客户连接'}
          </button>
          <button type="button" aria-expanded={showSnapshot} onClick={() => setShowSnapshot(!showSnapshot)}>
            {showSnapshot ? '收起固定快照' : '查看固定验收快照'}
          </button>
        </div>
      </div>
      {connection.data && <p role="status">{connection.data.message}</p>}
      {connection.isError && <p role="alert">连接测试未完成，请核对管理员权限、网络和接口配置。</p>}
      {showSnapshot && (
        <div>
          {snapshot.isPending ? (
            <p>正在读取固定快照…</p>
          ) : snapshot.isError ? (
            <p role="alert">固定快照暂不可读取，请联系管理员；客户数据接口可独立配置。</p>
          ) : (
            <>
              <p>{snapshot.data?.message}</p>
              {snapshot.data?.validation_cutoff_at && (
                <p>
                  验证冻结截止时间：<time>{snapshot.data.validation_cutoff_at}</time>；观测锚定日：
                  {snapshot.data.observation_anchor_date}
                </p>
              )}
              {!!snapshot.data?.coverage.length && (
                <div className="market-data-connection-table">
                  <table>
                    <caption>首批 16 个标的；固定快照不代表完整历史研究或交易资格</caption>
                    <thead>
                      <tr>
                        <th>资产 / 标的</th>
                        <th>验收观测</th>
                        <th>观测时间</th>
                        <th>来源 / 质量</th>
                      </tr>
                    </thead>
                    <tbody>
                      {snapshot.data.coverage.map((item) => {
                        const record = snapshot.data?.records.find(
                          (r) =>
                            r.instrument_id === item.instrument_id &&
                            r.metric === (item.asset_scope === 'cn_treasury_futures' ? 'close' : 'yield')
                        )
                        return (
                          <tr key={item.instrument_id}>
                            <th>
                              {ASSETS[item.asset_scope]} / {item.instrument_id}
                            </th>
                            <td>
                              {record?.value ?? '缺数据，请配置客户接口'}{' '}
                              {record?.unit === 'percent'
                                ? '%'
                                : record?.unit === 'price_per_100_face'
                                  ? '元/百元面值'
                                  : ''}
                              {record?.contract && ` · ${record.contract}`}
                            </td>
                            <td>
                              {record?.observed_at_precision === 'date'
                                ? `${record.observed_at.slice(0, 10)}（日频）`
                                : (record?.observed_at ?? '—')}
                            </td>
                            <td>
                              {record ? (
                                <details>
                                  <summary>
                                    {record.source} ·{' '}
                                    {record.quality_status === 'validation_only' ? '仅功能验收' : record.quality_status}
                                  </summary>
                                  <p>可获得时间：{record.available_at}</p>
                                  <p>依据：{AVAILABILITY[record.available_at_basis] ?? '来源记录'}</p>
                                  <p>获取时间：{record.retrieved_at}</p>
                                  <p>来源版本：{record.source_version}</p>
                                </details>
                              ) : (
                                '数据不足'
                              )}
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
              {snapshot.data?.limitations.map((text) => (
                <p key={text}>{text}</p>
              ))}
            </>
          )}
        </div>
      )}
    </aside>
  )
}
