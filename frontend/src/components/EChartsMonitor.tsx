import ReactECharts from './ECharts'
import * as echarts from 'echarts/core'
import { HeatmapChart, RadarChart, SunburstChart } from 'echarts/charts'
import { CalendarComponent, MatrixComponent, VisualMapComponent } from 'echarts/components'

// The lazy monitor dashboard is the only consumer of these heavier chart features.
// Importing the shared component first keeps one common ECharts runtime and React API.
echarts.use([
  HeatmapChart,
  RadarChart,
  SunburstChart,
  CalendarComponent,
  MatrixComponent,
  VisualMapComponent,
])

export default ReactECharts
