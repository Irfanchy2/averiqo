import type {
  IChartApi,
  IPrimitivePaneRenderer,
  IPrimitivePaneView,
  ISeriesApi,
  ISeriesPrimitive,
  PrimitivePaneViewZOrder,
  SeriesAttachedParameter,
  SeriesType,
  Time,
  UTCTimestamp,
} from "lightweight-charts";

type Target = Parameters<IPrimitivePaneRenderer["draw"]>[0];

/** A price band from `start` to `end` (null = extends to the right edge). */
export interface Zone {
  start: UTCTimestamp;
  end: UTCTimestamp | null;
  top: number;
  bottom: number;
  fill: string;
  border: string;
  label?: string;
}

/** A horizontal level drawn between two times (null end = right edge). */
export interface Segment {
  start: UTCTimestamp;
  end: UTCTimestamp | null;
  price: number;
  color: string;
  dashed?: boolean;
  label?: string;
}

/** Draws zones (order blocks, fair value gaps) and level segments (BOS/CHoCH, liquidity, MSNR)
 * beneath the candles. Coordinates come from the chart's own time and price scales, so overlays
 * pan and zoom with the data. */
export class ZonesPrimitive implements ISeriesPrimitive<Time> {
  private chart: IChartApi | null = null;
  private series: ISeriesApi<SeriesType> | null = null;
  private requestUpdate: (() => void) | null = null;
  private zones: Zone[] = [];
  private segments: Segment[] = [];
  private readonly view: IPrimitivePaneView;

  constructor() {
    const renderer: IPrimitivePaneRenderer = { draw: (target) => this.draw(target) };
    this.view = { zOrder: (): PrimitivePaneViewZOrder => "bottom", renderer: () => renderer };
  }

  attached(param: SeriesAttachedParameter<Time>): void {
    this.chart = param.chart as IChartApi;
    this.series = param.series as ISeriesApi<SeriesType>;
    this.requestUpdate = param.requestUpdate;
  }

  detached(): void {
    this.chart = null;
    this.series = null;
    this.requestUpdate = null;
  }

  paneViews(): readonly IPrimitivePaneView[] {
    return [this.view];
  }

  set(zones: Zone[], segments: Segment[]): void {
    this.zones = zones;
    this.segments = segments;
    this.requestUpdate?.();
  }

  private x(t: UTCTimestamp | null, width: number): number | null {
    if (t === null) return width;
    const c = this.chart?.timeScale().timeToCoordinate(t);
    return c === null || c === undefined ? null : c;
  }

  private draw(target: Target): void {
    const series = this.series;
    if (!series || !this.chart) return;
    target.useMediaCoordinateSpace(({ context: ctx, mediaSize }) => {
      ctx.save();
      ctx.font = "10px IBM Plex Mono, ui-monospace, monospace";
      ctx.textBaseline = "bottom";
      for (const z of this.zones) {
        const x1 = this.x(z.start, mediaSize.width);
        const x2 = this.x(z.end, mediaSize.width);
        const y1 = series.priceToCoordinate(z.top);
        const y2 = series.priceToCoordinate(z.bottom);
        if (x1 === null || x2 === null || y1 === null || y2 === null) continue;
        const left = Math.min(x1, x2);
        const w = Math.max(Math.abs(x2 - x1), 2);
        const top = Math.min(y1, y2);
        const h = Math.max(Math.abs(y2 - y1), 1);
        ctx.fillStyle = z.fill;
        ctx.fillRect(left, top, w, h);
        ctx.strokeStyle = z.border;
        ctx.lineWidth = 1;
        ctx.strokeRect(Math.round(left) + 0.5, Math.round(top) + 0.5, Math.round(w), Math.round(h));
        if (z.label) {
          ctx.fillStyle = z.border;
          ctx.fillText(z.label, left + 3, top + h - 2);
        }
      }
      for (const s of this.segments) {
        const x1 = this.x(s.start, mediaSize.width);
        const x2 = this.x(s.end, mediaSize.width);
        const y = series.priceToCoordinate(s.price);
        if (x1 === null || x2 === null || y === null) continue;
        ctx.strokeStyle = s.color;
        ctx.lineWidth = 1;
        ctx.setLineDash(s.dashed ? [4, 3] : []);
        ctx.beginPath();
        ctx.moveTo(x1, Math.round(y) + 0.5);
        ctx.lineTo(x2, Math.round(y) + 0.5);
        ctx.stroke();
        if (s.label) {
          ctx.setLineDash([]);
          ctx.fillStyle = s.color;
          ctx.fillText(s.label, Math.min(x1, x2) + 3, y - 2);
        }
      }
      ctx.restore();
    });
  }
}
