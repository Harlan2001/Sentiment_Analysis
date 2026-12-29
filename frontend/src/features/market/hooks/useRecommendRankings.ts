/**
 * 推荐排行榜数据 hook（S3-3）
 * 查询键包含资产及评分版本；每次后端请求重新校验当前研究与评分。
 */
import { useQuery } from '@tanstack/react-query'
import { fetchRecommendRankings, type RankingOptions } from '@/api/market'

export function useRecommendRankings(days: number, options: RankingOptions = {}) {
  return useQuery({
    queryKey: ['discover', 'rankings', days, options.asset_scope, options.instrument_id, options.horizon, 'multi_asset_v2'],
    queryFn: () => fetchRecommendRankings(days, options),
    staleTime: 60 * 1000,
  })
}
