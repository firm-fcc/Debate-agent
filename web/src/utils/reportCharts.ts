import { ReportScoreDimension } from '../types';

export interface MomentumDatum {
  label: string;
  userMomentum: number;
  agentMomentum: number;
  clashHeat: number;
}

export interface ChartPoint {
  x: number;
  y: number;
}

export interface RadarRingModel {
  level: number;
  points: string;
}

export interface RadarAxisModel extends ChartPoint {
  label: string;
  labelX: number;
  labelY: number;
  textAnchor: 'start' | 'middle' | 'end';
}

export interface RadarChartModel {
  width: number;
  height: number;
  centerX: number;
  centerY: number;
  rings: RadarRingModel[];
  axes: RadarAxisModel[];
  userPolygon: string;
  agentPolygon: string;
  userPoints: ChartPoint[];
  agentPoints: ChartPoint[];
}

export interface MomentumTickModel {
  value: number;
  y: number;
}

export interface MomentumPointModel {
  label: string;
  x: number;
  barX: number;
  barY: number;
  barWidth: number;
  barHeight: number;
  userY: number;
  agentY: number;
  heatValue: number;
  userValue: number;
  agentValue: number;
}

export interface MomentumChartModel {
  width: number;
  height: number;
  chartLeft: number;
  chartRight: number;
  chartTop: number;
  chartBottom: number;
  maxValue: number;
  yTicks: MomentumTickModel[];
  points: MomentumPointModel[];
  userPath: string;
  agentPath: string;
}

export interface MomentumTurningPointSource {
  id: string;
  markerLabel: string;
  fromLabel: string;
  toLabel: string;
}

export interface MomentumTurningPointMarkerModel {
  id: string;
  markerLabel: string;
  x: number;
  y: number;
  labelX: number;
  labelY: number;
  labelWidth: number;
  labelHeight: number;
  guideY1: number;
  guideY2: number;
}

function clampValue(value: number, min: number, max: number) {
  return Math.min(max, Math.max(min, value));
}

function polarToCartesian(
  centerX: number,
  centerY: number,
  radius: number,
  index: number,
  total: number
) {
  const angle = (Math.PI * 2 * index) / total - Math.PI / 2;

  return {
    x: centerX + Math.cos(angle) * radius,
    y: centerY + Math.sin(angle) * radius
  };
}

function formatPointList(points: ChartPoint[]) {
  return points.map((point) => `${point.x.toFixed(2)},${point.y.toFixed(2)}`).join(' ');
}

function buildLinePath(points: ChartPoint[]) {
  return points
    .map((point, index) => `${index === 0 ? 'M' : 'L'} ${point.x.toFixed(2)} ${point.y.toFixed(2)}`)
    .join(' ');
}

function buildRadarPoints(
  values: number[],
  maxValue: number,
  centerX: number,
  centerY: number,
  radius: number
) {
  return values.map((value, index) => {
    const normalizedValue = clampValue(value, 0, maxValue);
    const outerPoint = polarToCartesian(centerX, centerY, radius * (normalizedValue / maxValue), index, values.length);

    return {
      x: outerPoint.x,
      y: outerPoint.y
    };
  });
}

export function createRadarChartModel(dimensions: ReportScoreDimension[]): RadarChartModel {
  const width = 440;
  const height = 286;
  const centerX = 220;
  const centerY = 136;
  const radius = 84;
  const scoreValues = dimensions.flatMap((dimension) => [dimension.userScore, dimension.agentScore]);
  const isFivePointScale = scoreValues.length === 0 || Math.max(...scoreValues) <= 5;
  const maxValue = isFivePointScale ? 5 : 100;
  const total = Math.max(dimensions.length, 1);
  const levels = isFivePointScale ? [1, 2, 3, 4, 5] : [20, 40, 60, 80, 100];

  const rings = levels.map((level) => {
    const points = Array.from({ length: total }, (_, index) =>
      polarToCartesian(centerX, centerY, radius * (level / maxValue), index, total)
    );

    return {
      level,
      points: formatPointList(points)
    };
  });

  const axes = dimensions.map((dimension, index) => {
    const point = polarToCartesian(centerX, centerY, radius, index, total);
    const labelPoint = polarToCartesian(centerX, centerY, radius + 36, index, total);
    const xGap = labelPoint.x - centerX;
    const textAnchor: RadarAxisModel['textAnchor'] =
      xGap > 14 ? 'start' : xGap < -14 ? 'end' : 'middle';
    const estimatedLabelWidth = Math.max(68, dimension.label.length * 13);
    const safeLabelX =
      textAnchor === 'start'
        ? Math.min(width - estimatedLabelWidth, labelPoint.x)
        : textAnchor === 'end'
          ? Math.max(estimatedLabelWidth, labelPoint.x)
          : clampValue(labelPoint.x, width / 2 - 10, width / 2 + 10);

    return {
      label: dimension.label,
      x: point.x,
      y: point.y,
      labelX: safeLabelX,
      labelY: labelPoint.y + 4,
      textAnchor
    };
  });

  const userPoints = buildRadarPoints(
    dimensions.map((dimension) => dimension.userScore),
    maxValue,
    centerX,
    centerY,
    radius
  );
  const agentPoints = buildRadarPoints(
    dimensions.map((dimension) => dimension.agentScore),
    maxValue,
    centerX,
    centerY,
    radius
  );

  return {
    width,
    height,
    centerX,
    centerY,
    rings,
    axes,
    userPolygon: formatPointList(userPoints),
    agentPolygon: formatPointList(agentPoints),
    userPoints,
    agentPoints
  };
}

export function createMomentumChartModel(timeline: MomentumDatum[]): MomentumChartModel {
  const count = Math.max(timeline.length, 1);
  const width = Math.max(980, count * 90 + 160);
  const height = 300;
  const chartLeft = 68;
  const chartRight = width - 76;
  const chartTop = 28;
  const chartBottom = 226;
  const innerWidth = chartRight - chartLeft;
  const innerHeight = chartBottom - chartTop;
  const maxValue = Math.max(
    100,
    ...timeline.flatMap((segment) => [segment.userMomentum, segment.agentMomentum, segment.clashHeat])
  );
  const scaleY = (value: number) => chartBottom - (value / maxValue) * innerHeight;
  const spacing = count === 1 ? 0 : innerWidth / (count - 1);
  const barWidth = Math.min(70, Math.max(34, innerWidth / Math.max(count * 2.4, 3)));

  const points = timeline.map((segment, index) => {
    const x = count === 1 ? chartLeft + innerWidth / 2 : chartLeft + spacing * index;
    const barHeight = (segment.clashHeat / maxValue) * innerHeight;

    return {
      label: segment.label,
      x,
      barX: x - barWidth / 2,
      barY: chartBottom - barHeight,
      barWidth,
      barHeight,
      userY: scaleY(segment.userMomentum),
      agentY: scaleY(segment.agentMomentum),
      heatValue: segment.clashHeat,
      userValue: segment.userMomentum,
      agentValue: segment.agentMomentum
    };
  });

  const yTicks = Array.from({ length: 5 }, (_, index) => {
    const value = Math.round((maxValue / 5) * (index + 1));

    return {
      value,
      y: scaleY(value)
    };
  });

  return {
    width,
    height,
    chartLeft,
    chartRight,
    chartTop,
    chartBottom,
    maxValue,
    yTicks,
    points,
    userPath: buildLinePath(points.map((point) => ({ x: point.x, y: point.userY }))),
    agentPath: buildLinePath(points.map((point) => ({ x: point.x, y: point.agentY })))
  };
}

export function createMomentumTurningPointMarkers(
  chart: MomentumChartModel,
  turningPoints: MomentumTurningPointSource[]
): MomentumTurningPointMarkerModel[] {
  const pointIndexByLabel = new Map(chart.points.map((point, index) => [point.label, index]));
  const labelWidth = 78;
  const labelHeight = 26;

  return turningPoints
    .map((turningPoint, index) => {
      const fromIndex = pointIndexByLabel.get(turningPoint.fromLabel);
      const toIndex = pointIndexByLabel.get(turningPoint.toLabel);

      if (fromIndex == null || toIndex == null) {
        return null;
      }

      const leftPoint = chart.points[Math.min(fromIndex, toIndex)];
      const rightPoint = chart.points[Math.max(fromIndex, toIndex)];
      const leftGap = leftPoint.userValue - leftPoint.agentValue;
      const rightGap = rightPoint.userValue - rightPoint.agentValue;
      const denominator = leftGap - rightGap;
      const interpolation = Math.abs(denominator) < 1e-6 ? 0.5 : leftGap / denominator;
      const t = clampValue(interpolation, 0, 1);
      const x = leftPoint.x + (rightPoint.x - leftPoint.x) * t;
      const y = leftPoint.userY + (rightPoint.userY - leftPoint.userY) * t;
      const prefersBelow = y < chart.chartTop + 42;
      const verticalOffset = prefersBelow ? 16 : index % 2 === 0 ? 58 : 82;
      const rawLabelY = prefersBelow ? y + verticalOffset : y - verticalOffset;
      const labelY = clampValue(rawLabelY, chart.chartTop + 6, chart.chartBottom - labelHeight - 6);
      const labelX = clampValue(x - labelWidth / 2, chart.chartLeft + 8, chart.chartRight - labelWidth - 8);
      const guideY1 = labelY > y ? y + 11 : labelY + labelHeight;
      const guideY2 = labelY > y ? labelY : y - 11;

      return {
        id: turningPoint.id,
        markerLabel: turningPoint.markerLabel,
        x,
        y,
        labelX,
        labelY,
        labelWidth,
        labelHeight,
        guideY1,
        guideY2
      };
    })
    .filter((marker): marker is MomentumTurningPointMarkerModel => Boolean(marker));
}