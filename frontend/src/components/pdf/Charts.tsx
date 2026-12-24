/**
 * pdf/Charts.tsx — Pure SVG vector charts, thermal legend, and QR code renderer
 * for the 12-page A4 OpenPlanet City Climate Risk Dossier.
 */

import type { ReactNode } from 'react';
import { Svg, G, Rect, Line, Polyline, Circle, Text, Defs, LinearGradient, Stop } from '@react-pdf/renderer';
import {
  NAVY,
  INK,
  MUTED,
  RULE,
  RULE_DARK,
  CRIMSON,
  TEAL,
  AMBER,
  SKY,
  CONTENT_W,
} from './styles';
import { encodeQrMatrix } from './qrCode';

function niceMax(v: number): number {
  if (!Number.isFinite(v) || v <= 0) return 1;
  const pow = Math.pow(10, Math.floor(Math.log10(v)));
  const n = v / pow;
  const step = n <= 1 ? 1 : n <= 2 ? 2 : n <= 5 ? 5 : 10;
  return step * pow;
}

export function SvgText({
  x,
  y,
  children,
  fill = INK,
  size = 6.8,
  bold = false,
  anchor,
}: {
  x: number;
  y: number;
  children: ReactNode;
  fill?: string;
  size?: number;
  bold?: boolean;
  anchor?: 'start' | 'middle' | 'end';
}): ReactNode {
  return (
    <Text
      x={x}
      y={y}
      fill={fill}
      textAnchor={anchor}
      style={{ fontSize: size, fontFamily: bold ? 'Helvetica-Bold' : 'Helvetica' }}
    >
      {children}
    </Text>
  );
}

// ── BarChart (single or Baseline vs Mitigated pairs) ──────────────────────────

export function BarChart({
  data,
  color,
  unit,
  width = CONTENT_W,
  height = 132,
  secondaryColor = TEAL,
  primaryLabel,
  secondaryLabel,
  formatVal,
}: {
  data: { label: string; value: number | null; mitigated?: number | null }[];
  color: string;
  unit: string;
  width?: number;
  height?: number;
  secondaryColor?: string;
  primaryLabel?: string;
  secondaryLabel?: string;
  formatVal?: (v: number) => string;
}) {
  const hasPairs = data.some((d) => typeof d.mitigated === 'number' && Number.isFinite(d.mitigated));
  const padL = 42;
  const padR = 12;
  const padT = 14;
  const padB = hasPairs ? 30 : 22;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const maxRaw = Math.max(1, ...data.flatMap((d) => [d.value ?? 0, d.mitigated ?? 0]));
  const max = niceMax(maxRaw);
  const n = Math.max(1, data.length);
  const slot = plotW / n;
  const barW = hasPairs ? Math.min(26, slot * 0.28) : Math.min(44, slot * 0.48);
  const yOf = (v: number) => padT + plotH - (Math.max(0, v) / max) * plotH;
  const fmt = formatVal ?? ((v: number) => String(Math.round(v)));

  return (
    <Svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      {[0, 0.5, 1].map((f, i) => {
        const y = padT + plotH - f * plotH;
        return (
          <G key={`g${i}`}>
            <Line x1={padL} y1={y} x2={width - padR} y2={y} stroke={RULE} strokeWidth={0.5} />
            <SvgText x={padL - 5} y={y + 2.5} fill={MUTED} size={6.4} anchor="end">
              {fmt(max * f)}
            </SvgText>
          </G>
        );
      })}
      <Line x1={padL} y1={padT} x2={padL} y2={padT + plotH} stroke={RULE_DARK} strokeWidth={0.7} />
      <Line x1={padL} y1={padT + plotH} x2={width - padR} y2={padT + plotH} stroke={NAVY} strokeWidth={0.75} />
      {data.map((d, i) => {
        const cx = padL + slot * (i + 0.5);
        if (d.value === null) {
          return (
            <SvgText key={`b${i}`} x={cx} y={padT + plotH + 12} fill={MUTED} anchor="middle">
              {d.label}
            </SvgText>
          );
        }
        const x1 = hasPairs ? cx - barW - 2 : cx - barW / 2;
        const y1 = yOf(d.value);
        return (
          <G key={`b${i}`}>
            <Rect x={x1} y={y1} width={barW} height={Math.max(1, padT + plotH - y1)} fill={color} />
            <SvgText x={x1 + barW / 2} y={y1 - 2.5} fill={INK} size={6.2} bold anchor="middle">
              {fmt(d.value)}
            </SvgText>
            {hasPairs && typeof d.mitigated === 'number' && Number.isFinite(d.mitigated) && (
              <G>
                <Rect
                  x={cx + 2}
                  y={yOf(d.mitigated)}
                  width={barW}
                  height={Math.max(1, padT + plotH - yOf(d.mitigated))}
                  fill={secondaryColor}
                />
                <SvgText x={cx + 2 + barW / 2} y={yOf(d.mitigated) - 2.5} fill={TEAL} size={6.2} bold anchor="middle">
                  {fmt(d.mitigated)}
                </SvgText>
              </G>
            )}
            <SvgText x={cx} y={padT + plotH + 12} fill={MUTED} size={6.8} anchor="middle">
              {d.label}
            </SvgText>
          </G>
        );
      })}
      <SvgText x={padL} y={8} fill={MUTED} size={6.3} bold>
        {unit}
      </SvgText>
      {hasPairs && (
        <G>
          <Rect x={padL} y={height - 10} width={8} height={4} fill={color} />
          <SvgText x={padL + 11} y={height - 6.5} fill={INK} size={6.3}>
            {primaryLabel ?? 'Unmitigated'}
          </SvgText>
          <Rect x={padL + 95} y={height - 10} width={8} height={4} fill={secondaryColor} />
          <SvgText x={padL + 106} y={height - 6.5} fill={INK} size={6.3}>
            {secondaryLabel ?? 'Mitigated (Active)'}
          </SvgText>
        </G>
      )}
    </Svg>
  );
}

// ── HistoricalErasChart (3-decade observed Peak vs Mean) ──────────────────────

export function HistoricalErasChart({
  eras,
  width = CONTENT_W,
  height = 136,
}: {
  eras: { label: string; peak: number | null; mean: number | null }[];
  width?: number;
  height?: number;
}) {
  const padL = 36;
  const padR = 12;
  const padT = 14;
  const padB = 30;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const vals = eras.flatMap((e) => [e.peak, e.mean]).filter((v): v is number => v !== null);
  const minV = vals.length ? Math.floor(Math.min(...vals) / 5) * 5 - 2 : 0;
  const maxV = vals.length ? Math.ceil(Math.max(...vals) / 5) * 5 + 2 : 40;
  const span = Math.max(10, maxV - minV);
  const n = Math.max(1, eras.length);
  const slot = plotW / n;
  const barW = Math.min(28, slot * 0.28);
  const yOf = (v: number) => padT + plotH - ((v - minV) / span) * plotH;

  return (
    <Svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      {[0, 0.5, 1].map((f, i) => {
        const val = minV + f * span;
        const y = padT + plotH - f * plotH;
        return (
          <G key={`hg${i}`}>
            <Line x1={padL} y1={y} x2={width - padR} y2={y} stroke={RULE} strokeWidth={0.5} />
            <SvgText x={padL - 5} y={y + 2.5} fill={MUTED} size={6.4} anchor="end">
              {val.toFixed(0)}°
            </SvgText>
          </G>
        );
      })}
      <Line x1={padL} y1={padT + plotH} x2={width - padR} y2={padT + plotH} stroke={NAVY} strokeWidth={0.75} />
      {eras.map((e, i) => {
        const cx = padL + slot * (i + 0.5);
        return (
          <G key={`he${i}`}>
            {e.peak !== null && (
              <G>
                <Rect x={cx - barW - 2} y={yOf(e.peak)} width={barW} height={Math.max(1, padT + plotH - yOf(e.peak))} fill={CRIMSON} />
                <SvgText x={cx - barW / 2 - 2} y={yOf(e.peak) - 2.5} fill={CRIMSON} size={6.2} bold anchor="middle">
                  {e.peak.toFixed(1)}°
                </SvgText>
              </G>
            )}
            {e.mean !== null && (
              <G>
                <Rect x={cx + 2} y={yOf(e.mean)} width={barW} height={Math.max(1, padT + plotH - yOf(e.mean))} fill="#64748B" />
                <SvgText x={cx + barW / 2 + 2} y={yOf(e.mean) - 2.5} fill={INK} size={6.2} bold anchor="middle">
                  {e.mean.toFixed(1)}°
                </SvgText>
              </G>
            )}
            <SvgText x={cx} y={padT + plotH + 12} fill={MUTED} size={6.6} anchor="middle">
              {e.label}
            </SvgText>
          </G>
        );
      })}
      <Rect x={padL} y={height - 10} width={8} height={4} fill={CRIMSON} />
      <SvgText x={padL + 11} y={height - 6.5} fill={INK} size={6.3}>
        Peak 5-day Tx5d (°C)
      </SvgText>
      <Rect x={padL + 108} y={height - 10} width={8} height={4} fill="#64748B" />
      <SvgText x={padL + 119} y={height - 6.5} fill={INK} size={6.3}>
        Decadal Mean Temp (°C)
      </SvgText>
    </Svg>
  );
}

// ── DualSspLineChart (SSP2-4.5 vs SSP5-8.5) ───────────────────────────────────

export function DualSspLineChart({
  years,
  series,
  unit,
  width = CONTENT_W,
  height = 148,
  zeroBased = false,
  thresholds = [],
}: {
  years: number[];
  series: { name: string; color: string; dashed?: boolean; points: (number | null)[] }[];
  unit: string;
  width?: number;
  height?: number;
  zeroBased?: boolean;
  thresholds?: { value: number; label: string; color: string }[];
}) {
  const padL = 40;
  const padR = 16;
  const padT = 14;
  const padB = 34;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const all = [
    ...series.flatMap((se) => se.points.filter((p): p is number => p !== null)),
    ...thresholds.map((t) => t.value),
  ];
  const minV = zeroBased ? 0 : all.length ? Math.floor(Math.min(...all) - 2) : 0;
  const maxV = all.length ? Math.ceil(Math.max(...all) + 2) : 10;
  const span = Math.max(1, maxV - minV);
  const n = Math.max(1, years.length);
  const xOf = (i: number) => padL + (n === 1 ? plotW / 2 : (plotW * i) / (n - 1));
  const yOf = (v: number) => padT + plotH - ((v - minV) / span) * plotH;

  return (
    <Svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      {[0, 0.25, 0.5, 0.75, 1].map((f, i) => {
        const y = padT + plotH - f * plotH;
        const val = minV + f * span;
        return (
          <G key={`lg${i}`}>
            <Line x1={padL} y1={y} x2={width - padR} y2={y} stroke={RULE} strokeWidth={0.5} />
            <SvgText x={padL - 5} y={y + 2.5} fill={MUTED} size={6.3} anchor="end">
              {val.toFixed(1)}
            </SvgText>
          </G>
        );
      })}
      {thresholds.map((t, ti) => {
        const ty = yOf(t.value);
        if (ty < padT || ty > padT + plotH) return null;
        return (
          <G key={`th${ti}`}>
            <Line
              x1={padL}
              y1={ty}
              x2={width - padR}
              y2={ty}
              stroke={t.color}
              strokeWidth={0.9}
              strokeDasharray="4,3"
            />
            <SvgText x={width - padR - 2} y={ty - 2.5} fill={t.color} size={5.9} bold anchor="end">
              {t.label}
            </SvgText>
          </G>
        );
      })}
      <Line x1={padL} y1={padT} x2={padL} y2={padT + plotH} stroke={RULE_DARK} strokeWidth={0.7} />
      <Line x1={padL} y1={padT + plotH} x2={width - padR} y2={padT + plotH} stroke={NAVY} strokeWidth={0.75} />
      {years.map((yr, i) => (
        <SvgText key={`x${i}`} x={xOf(i)} y={padT + plotH + 12} fill={MUTED} size={6.8} anchor="middle">
          {yr}
        </SvgText>
      ))}
      {series.map((se, si) => {
        const pts = se.points
          .map((p, i) => (p === null ? null : `${xOf(i)},${yOf(p)}`))
          .filter((p): p is string => p !== null)
          .join(' ');
        return (
          <G key={`ls${si}`}>
            {pts.length > 0 && (
              <Polyline
                points={pts}
                stroke={se.color}
                strokeWidth={1.7}
                fill="none"
                strokeDasharray={se.dashed ? '4,2.5' : undefined}
              />
            )}
            {se.points.map((p, i) =>
              p === null ? null : (
                <G key={`pt${si}-${i}`}>
                  <Circle cx={xOf(i)} cy={yOf(p)} r={2.5} fill={se.color} />
                  <SvgText x={xOf(i)} y={yOf(p) - 5} fill={se.color} size={6} bold anchor="middle">
                    {p.toFixed(1)}
                  </SvgText>
                </G>
              ),
            )}
          </G>
        );
      })}
      <SvgText x={padL} y={8} fill={MUTED} size={6.3} bold>
        {unit}
      </SvgText>
      {series.map((se, si) => (
        <G key={`leg${si}`}>
          <Line
            x1={padL + si * 155}
            y1={height - 9}
            x2={padL + si * 155 + 14}
            y2={height - 9}
            stroke={se.color}
            strokeWidth={1.8}
            strokeDasharray={se.dashed ? '3,2' : undefined}
          />
          <SvgText x={padL + si * 155 + 18} y={height - 6.5} fill={INK} size={6.3}>
            {se.name}
          </SvgText>
        </G>
      ))}
    </Svg>
  );
}

// ── WbtThresholdChart (with 28°C Danger & 31°C Lethal dashed lines) ───────────

export function WbtThresholdChart({
  years,
  primaryWbt,
  comparisonWbt,
  primaryLabel,
  comparisonLabel,
  width = CONTENT_W,
  height = 148,
}: {
  years: number[];
  primaryWbt: (number | null)[];
  comparisonWbt?: (number | null)[];
  primaryLabel: string;
  comparisonLabel?: string;
  width?: number;
  height?: number;
}) {
  const series: { name: string; color: string; dashed?: boolean; points: (number | null)[] }[] = [
    { name: primaryLabel, color: SKY, points: primaryWbt },
  ];
  if (comparisonWbt?.some((v) => v !== null) && comparisonLabel) {
    series.push({ name: comparisonLabel, color: CRIMSON, dashed: true, points: comparisonWbt });
  }
  return (
    <DualSspLineChart
      years={years}
      series={series}
      unit="Peak Wet-Bulb (°C)"
      width={width}
      height={height}
      thresholds={[
        { value: 28.0, label: '28°C Danger (Labor Stress)', color: AMBER },
        { value: 31.0, label: '31°C Lethal Risk (Vecellio 2022)', color: CRIMSON },
        { value: 35.0, label: '35°C Theoretical Limit', color: '#7F1D1D' },
      ]}
    />
  );
}

// ── EconomicStackedChart (Macro vs Acute vs Blended Total) ────────────────────

export function EconomicBreakdownChart({
  macroUsd,
  acuteUsd,
  blendedUsd,
  width = CONTENT_W,
  height = 108,
}: {
  macroUsd: number | null;
  acuteUsd: number | null;
  blendedUsd: number | null;
  width?: number;
  height?: number;
}) {
  const rows = [
    { label: 'L_macro (Burke 2018 proxy)', value: macroUsd ?? 0, color: SKY },
    { label: 'L_acute (WBGT labor / infra)', value: acuteUsd ?? 0, color: AMBER },
    { label: 'Blended Total (w = 0.35)', value: blendedUsd ?? 0, color: CRIMSON },
  ];
  const maxV = Math.max(1, ...rows.map((r) => r.value));
  const labelW = 148;
  const valW = 84;
  const trackW = width - labelW - valW - 10;

  const fmtShort = (v: number) => {
    if (v <= 0) return '$0';
    if (v >= 1e9) return `$${(v / 1e9).toFixed(2)}B`;
    if (v >= 1e6) return `$${(v / 1e6).toFixed(2)}M`;
    if (v >= 1e3) return `$${(v / 1e3).toFixed(1)}K`;
    return `$${Math.round(v).toLocaleString('en-US')}`;
  };

  return (
    <Svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      {rows.map((r, i) => {
        const y = 14 + i * 30;
        const barW = r.value > 0 ? Math.max(3, (r.value / maxV) * trackW) : 0;
        return (
          <G key={`eb${i}`}>
            <SvgText x={0} y={y + 10} fill={INK} size={6.9} bold={i === 2}>
              {r.label}
            </SvgText>
            <Rect x={labelW} y={y} width={trackW} height={14} fill="#F1F5F9" rx={2} />
            {barW > 0 && <Rect x={labelW} y={y} width={barW} height={14} fill={r.color} rx={2} />}
            <SvgText x={width - 2} y={y + 10} fill={NAVY} size={6.9} bold anchor="end">
              {r.value > 0 ? fmtShort(r.value) : '—'}
            </SvgText>
          </G>
        );
      })}
    </Svg>
  );
}

// ── ThermalLegendSvg (exact 4-stop ramp synced to cooled domain) ──────────────

export function ThermalLegendSvg({
  stops,
  width = CONTENT_W,
  height = 38,
}: {
  stops: Array<{ temp: number; label: string; color: string }>;
  width?: number;
  height?: number;
}) {
  const barX = 4;
  const barW = width - 8;
  return (
    <Svg width={width} height={height} viewBox={`0 0 ${width} ${height}`}>
      <Defs>
        <LinearGradient id="openplanetThermalRamp" x1="0" y1="0" x2="1" y2="0">
          <Stop offset="0%" stopColor="#2DD4BF" />
          <Stop offset="35%" stopColor="#FACC15" />
          <Stop offset="70%" stopColor="#FB7185" />
          <Stop offset="100%" stopColor="#E11D48" />
        </LinearGradient>
      </Defs>
      <Rect x={barX} y={4} width={barW} height={11} rx={2} fill="url(#openplanetThermalRamp)" stroke="#CBD5E1" strokeWidth={0.5} />
      {stops.map((st, i) => {
        const frac = stops.length > 1 ? i / (stops.length - 1) : 0;
        const x = barX + frac * barW;
        const anchor = i === 0 ? 'start' : i === stops.length - 1 ? 'end' : 'middle';
        return (
          <G key={`tl${i}`}>
            <Line x1={x} y1={15} x2={x} y2={19} stroke={NAVY} strokeWidth={0.6} />
            <SvgText x={x} y={29} fill={NAVY} size={6.5} bold anchor={anchor}>
              {st.label}C
            </SvgText>
          </G>
        );
      })}
    </Svg>
  );
}

// ── QrCodeSvg (vector QR encoding live dashboard URL) ────────────────────────

export function QrCodeSvg({
  value,
  size = 86,
}: {
  value: string;
  size?: number;
}) {
  const matrix = encodeQrMatrix(value);
  const count = matrix.length;
  const quiet = 2;
  const total = count + quiet * 2;
  const cell = size / total;
  const rects: ReactNode[] = [];
  for (let r = 0; r < count; r++) {
    for (let c = 0; c < count; c++) {
      if (matrix[r][c]) {
        rects.push(
          <Rect
            key={`q${r}-${c}`}
            x={(c + quiet) * cell}
            y={(r + quiet) * cell}
            width={cell + 0.08}
            height={cell + 0.08}
            fill={NAVY}
          />,
        );
      }
    }
  }
  return (
    <Svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
      <Rect x={0} y={0} width={size} height={size} fill="#FFFFFF" stroke={RULE_DARK} strokeWidth={0.6} />
      {rects}
    </Svg>
  );
}
