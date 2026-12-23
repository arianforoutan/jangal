import React, { useEffect, useMemo, useRef } from 'react';
import L from 'leaflet';
import { CircleMarker, Polygon, Polyline, TileLayer, useMap, useMapEvents } from 'react-leaflet';
import type { GeoJSONGeometry } from '../../types/api';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1';

export type BasemapStyle = 'osm' | 'topo' | 'imagery';

const CUSTOM_TILE_URL = import.meta.env.VITE_MAP_TILE_URL || '';
const BASEMAP_ATTRIBUTIONS: Record<BasemapStyle, string> = {
  osm: '&copy; OpenStreetMap contributors',
  topo: '&copy; Esri &amp; OpenStreetMap contributors',
  imagery: '&copy; Esri World Imagery',
};

export const DEFAULT_ZAGROS_CENTER: [number, number] = [33.68, 46.345];

export function wgs84ArrayToLeafletBounds(
  wgs84?: number[] | null,
  padDeg = 0.0025,
): L.LatLngBoundsExpression | undefined {
  if (!wgs84 || wgs84.length !== 4) return undefined;
  const [minLon, minLat, maxLon, maxLat] = wgs84;
  if (
    !Number.isFinite(minLon) ||
    !Number.isFinite(minLat) ||
    !Number.isFinite(maxLon) ||
    !Number.isFinite(maxLat) ||
    minLon >= maxLon ||
    minLat >= maxLat
  ) {
    return undefined;
  }
  return [
    [minLat - padDeg, minLon - padDeg],
    [maxLat + padDeg, maxLon + padDeg],
  ];
}

export const BaseTileLayer: React.FC<{
  style?: BasemapStyle;
  showScale?: boolean;
  onTileWarning?: (hasError: boolean) => void;
}> = ({ style = 'osm', showScale = false, onTileWarning }) => {
  const map = useMap();
  const errorCountRef = useRef(0);

  // Keep Leaflet viewport synced whenever container or side panels resize/collapse
  useEffect(() => {
    let alive = true;
    const container = map.getContainer();
    const invalidate = () => {
      if (!alive) return;
      try {
        const el = map.getContainer();
        const loaded = Boolean((map as unknown as { _loaded?: boolean })._loaded);
        if (loaded && el && el.isConnected && el.clientWidth > 0 && el.clientHeight > 0) {
          map.invalidateSize({ animate: false });
        }
      } catch {
        // Ignore resize callback during map unmount
      }
    };
    const t1 = window.setTimeout(invalidate, 50);
    const t2 = window.setTimeout(invalidate, 250);
    let observer: ResizeObserver | null = null;
    if (typeof ResizeObserver !== 'undefined' && container) {
      observer = new ResizeObserver(() => {
        invalidate();
      });
      observer.observe(container);
    }
    return () => {
      alive = false;
      window.clearTimeout(t1);
      window.clearTimeout(t2);
      observer?.disconnect();
    };
  }, [map]);

  useEffect(() => {
    if (!showScale) return;
    const scaleCtrl = L.control.scale({ imperial: false, metric: true, position: 'bottomleft' });
    scaleCtrl.addTo(map);
    return () => {
      scaleCtrl.remove();
    };
  }, [map, showScale]);

  const url = CUSTOM_TILE_URL || `${API_BASE}/rasters/basemap/${style}/{z}/{x}/{y}.png`;
  const attr = import.meta.env.VITE_MAP_ATTRIBUTION || BASEMAP_ATTRIBUTIONS[style];

  return (
    <TileLayer
      key={`base-${style}`}
      url={url}
      attribution={attr}
      maxNativeZoom={18}
      maxZoom={19}
      keepBuffer={3}
      eventHandlers={{
        loading: () => {
          errorCountRef.current = 0;
          onTileWarning?.(false);
        },
        tileerror: () => {
          errorCountRef.current += 1;
          onTileWarning?.(true);
        },
      }}
    />
  );
};

export const RasterOverlayTileLayer: React.FC<{
  url: string;
  wgs84Bounds?: number[] | null;
  opacity?: number;
  zIndex?: number;
  onTileWarning?: (hasError: boolean) => void;
}> = ({ url, wgs84Bounds, opacity = 0.94, zIndex = 300, onTileWarning }) => {
  const bounds = useMemo(() => wgs84ArrayToLeafletBounds(wgs84Bounds), [wgs84Bounds]);
  const errRef = useRef(0);

  return (
    <TileLayer
      key={url}
      url={url}
      bounds={bounds}
      opacity={opacity}
      zIndex={zIndex}
      minZoom={7}
      maxNativeZoom={17}
      maxZoom={19}
      keepBuffer={4}
      eventHandlers={{
        loading: () => {
          errRef.current = 0;
          onTileWarning?.(false);
        },
        tileerror: () => {
          errRef.current += 1;
          onTileWarning?.(true);
        },
      }}
    />
  );
};

export function createPlotDivIcon(selected = false): L.DivIcon {
  const size = selected ? 16 : 12;
  const bg = selected ? '#1d4ed8' : '#0284c7';
  return L.divIcon({
    className: '',
    html: `<div style="width:${size}px;height:${size}px;border-radius:9999px;background:${bg};border:2px solid #ffffff;box-shadow:0 1px 3px rgba(0,0,0,0.4);"></div>`,
    iconSize: [size, size],
    iconAnchor: [size / 2, size / 2],
  });
}

export function extractGeometryBounds(geom?: GeoJSONGeometry | null): L.LatLngBounds | null {
  if (!geom) return null;
  try {
    const layer = L.geoJSON(geom as never);
    const b = layer.getBounds();
    return b.isValid() ? b : null;
  } catch {
    return null;
  }
}

export const FitToGeometries: React.FC<{
  geometries: (GeoJSONGeometry | null | undefined)[];
  focusGeometry?: GeoJSONGeometry | null;
  fitKey?: string;
  maxZoom?: number;
  focusMaxZoom?: number;
}> = ({ geometries, focusGeometry, fitKey, maxZoom = 15, focusMaxZoom = 16 }) => {
  const map = useMap();
  const lastFitKeyRef = useRef<string | null>(null);

  useEffect(() => {
    if (fitKey !== undefined) {
      if (lastFitKeyRef.current === fitKey) {
        return;
      }
      lastFitKeyRef.current = fitKey;
    }

    if (focusGeometry) {
      const fb = extractGeometryBounds(focusGeometry);
      if (fb) {
        map.fitBounds(fb, { padding: [40, 40], maxZoom: focusMaxZoom });
        return;
      }
    }
    let combined: L.LatLngBounds | null = null;
    for (const g of geometries) {
      const b = extractGeometryBounds(g);
      if (b) {
        combined = combined ? combined.extend(b) : b;
      }
    }
    if (combined && combined.isValid()) {
      map.fitBounds(combined, { padding: [28, 28], maxZoom });
    }
  }, [map, geometries, focusGeometry, fitKey, maxZoom, focusMaxZoom]);

  return null;
};

export const MapClickPicker: React.FC<{
  onPickPoint: (lon: number, lat: number) => void;
  enabled?: boolean;
}> = ({ onPickPoint, enabled = true }) => {
  useMapEvents({
    click(e) {
      if (!enabled) return;
      onPickPoint(Number(e.latlng.lng.toFixed(6)), Number(e.latlng.lat.toFixed(6)));
    },
  });
  return null;
};

export const PolygonDrawLayer: React.FC<{
  active: boolean;
  vertices: [number, number][]; // [lon, lat]
  onAddVertex: (lon: number, lat: number) => void;
}> = ({ active, vertices, onAddVertex }) => {
  useMapEvents({
    click(e) {
      if (!active) return;
      onAddVertex(Number(e.latlng.lng.toFixed(6)), Number(e.latlng.lat.toFixed(6)));
    },
  });

  const latLngs: [number, number][] = vertices.map(([lon, lat]) => [lat, lon]);

  return (
    <>
      {latLngs.length >= 3 && (
        <Polygon
          positions={latLngs}
          pathOptions={{
            color: '#0284c7',
            weight: 2.5,
            fillColor: '#38bdf8',
            fillOpacity: 0.22,
            dashArray: '5 4',
          }}
        />
      )}
      {latLngs.length === 2 && (
        <Polyline positions={latLngs} pathOptions={{ color: '#0284c7', weight: 2.5, dashArray: '5 4' }} />
      )}
      {latLngs.map((pos, idx) => (
        <CircleMarker
          key={`draw-v-${idx}`}
          center={pos}
          radius={idx === 0 ? 6 : 4.5}
          pathOptions={{
            color: '#ffffff',
            weight: 2,
            fillColor: idx === 0 ? '#15803d' : '#0284c7',
            fillOpacity: 1,
          }}
        />
      ))}
    </>
  );
};

export const ClippedRasterTileLayer: React.FC<{
  url: string;
  wgs84Bounds?: number[] | null;
  opacity?: number;
  splitPercent: number; // 0..100 from left of map container
  side: 'left' | 'right';
  zIndex?: number;
  onTileWarning?: (hasError: boolean) => void;
}> = ({ url, wgs84Bounds, opacity = 0.95, splitPercent, side, zIndex = 310, onTileWarning }) => {
  const map = useMap();
  const layerRef = useRef<L.TileLayer | null>(null);
  const bounds = useMemo(() => wgs84ArrayToLeafletBounds(wgs84Bounds), [wgs84Bounds]);

  useEffect(() => {
    const updateClip = () => {
      const layer = layerRef.current;
      if (!layer) return;
      const container = layer.getContainer();
      if (!container) return;

      const size = map.getSize();
      const dividerX = Math.round((Math.max(0, Math.min(100, splitPercent)) / 100) * size.x);
      const nw = map.containerPointToLayerPoint([side === 'left' ? 0 : dividerX, 0]);
      const se = map.containerPointToLayerPoint([side === 'left' ? dividerX : size.x, size.y]);
      container.style.clip = `rect(${nw.y}px, ${se.x}px, ${se.y}px, ${nw.x}px)`;
    };

    updateClip();
    const timer = window.setTimeout(updateClip, 60);
    map.on('move zoom resize viewreset', updateClip);
    return () => {
      window.clearTimeout(timer);
      map.off('move zoom resize viewreset', updateClip);
    };
  }, [map, splitPercent, side, url]);

  return (
    <TileLayer
      ref={layerRef}
      url={url}
      bounds={bounds}
      opacity={opacity}
      zIndex={zIndex}
      minZoom={7}
      maxNativeZoom={17}
      maxZoom={19}
      keepBuffer={4}
      eventHandlers={{
        loading: () => onTileWarning?.(false),
        tileerror: () => onTileWarning?.(true),
      }}
    />
  );
};
