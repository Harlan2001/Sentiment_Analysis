import { useQuery } from '@tanstack/react-query'
import { fetchForecastReport, fetchForecastHistory, fetchForecastDiagnosis, fetchForecastCapabilities, fetchForecastQualification } from '@/api/market'
import type { ForecastResponse } from '@/types'

// 导出API函数供外部使用
export { fetchForecastReport, fetchForecastHistory, fetchForecastDiagnosis, fetchForecastCapabilities }

// 获取预测报告
export const useForecastReport = (date?: string, enabled: boolean = true) => {
  return useQuery({
    queryKey: ['forecast', 'report', date],
    queryFn: () => fetchForecastReport(date),
    enabled,
    staleTime: 5 * 60 * 1000, // 5分钟
    select: (data: ForecastResponse) => ({
      ...data,
      // 按类型分类预测
      predictionsByType: data.reports.reduce((acc: any, report) => {
        const type = report.forecast_type
        if (!acc[type]) acc[type] = []
        acc[type].push(report)
        return acc
      }, {}),
      // 按日期排序
      sortedReports: [...data.reports].sort(
        (a, b) => new Date(b.trade_date).getTime() - new Date(a.trade_date).getTime()
      ),
      // 页面主体必须优先使用 full_report，避免同日更晚写入的单周期记录抢占主报告。
      // 没有 full_report 时保留旧的回退行为，供异常/兼容场景展示。
      latestReport: (() => {
        const fullReports = data.reports.filter((report) => report.forecast_type === 'full_report')
        const candidates = fullReports.length ? fullReports : data.reports
        return candidates.length
          ? candidates.reduce((latest, current) =>
              new Date(current.created_at) > new Date(latest.created_at) ? current : latest
            )
          : undefined
      })(),
    }),
  })
}

// 获取预测历史
export const useForecastHistory = (limit: number = 30, enabled: boolean = true) => {
  return useQuery({
    queryKey: ['forecast', 'history', limit],
    queryFn: () => fetchForecastHistory(limit),
    enabled,
    staleTime: 10 * 60 * 1000, // 10分钟
  })
}

export const useForecastCapabilities = () => {
  return useQuery({
    queryKey: ['forecast', 'capabilities'],
    queryFn: fetchForecastCapabilities,
    staleTime: 30 * 60 * 1000,
  })
}

export const useForecastQualification = (targetKey: string) => useQuery({
  queryKey: ['forecast', 'qualification', targetKey],
  queryFn: () => fetchForecastQualification(targetKey),
  enabled: Boolean(targetKey),
  staleTime: 60_000,
})

// 获取预测诊断（准确度诊断）：历史预测与事后实际收益率对账
export const useForecastDiagnosis = () => {
  return useQuery({
    queryKey: ['forecast', 'diagnosis'],
    queryFn: fetchForecastDiagnosis,
    staleTime: 10 * 60 * 1000, // 诊断结论不常变，缓存久一些
  })
}
