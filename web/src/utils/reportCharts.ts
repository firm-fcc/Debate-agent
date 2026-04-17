import { ReportScoreDimension, ReportTimelineSegment } from '../types';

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
    const outerPoint = polarToCartesian(centerX, centerY, radius * (value / maxValue), index, values.length);

    return {
      x: outerPoint.x,
      y: outerPoint.y
    };
  });
}

export function createRadarChartModel(dimensions: ReportScoreDimension[]): RadarChartModel {
  const width = 360;
  const height = 320;
  const centerX = 180;
  const centerY = 152;
  const radius = 108;
  const maxValue = 100;
  const total = Math.max(dimensions.length, 1);
  const levels = [20, 40, 60, 80, 100];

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
    const labelPoint = polarToCartesian(centerX, centerY, radius + 28, index, total);
    const xGap = labelPoint.x - centerX;
    const textAnchor: RadarAxisModel['textAnchor'] =
      xGap > 14 ? 'start' : xGap < -14 ? 'end' : 'middle';

    return {
      label: dimension.label,
      x: point.x,
      y: point.y,
      labelX: labelPoint.x,
      labelY: labelPoint.y + 5,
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

export function createMomentumChartModel(timeline: ReportTimelineSegment[]): MomentumChartModel {
  const width = 620;
  const height = 280;
  const chartLeft = 54;
  const chartRight = width - 30;
  const chartTop = 24;
  const chartBottom = 218;
  const innerWidth = chartRight - chartLeft;
  const innerHeight = chartBottom - chartTop;
  const count = Math.max(timeline.length, 1);
  const maxValue = Math.max(
    100,
    ...timeline.flatMap((segment) => [segment.userMomentum, segment.agentMomentum, segment.clashHeat])
  );
  const scaleY = (value: number) => chartBottom - (value / maxValue) * innerHeight;
  const spacing = count === 1 ? 0 : innerWidth / (count - 1);
  const barWidth = Math.min(82, Math.max(38, innerWidth / Math.max(count * 2.2, 3)));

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