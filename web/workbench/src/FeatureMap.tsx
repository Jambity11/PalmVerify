import { useEffect, useRef, useState } from 'react'
import { ChartScatter, ListFilter, Minus, Plus, Scan, Star, Diamond } from 'lucide-react'

type Selection = { personId: string | null; locate: boolean }
export type Palette = Map<string, string>

export function FeatureMap({ token, revision, selection, onSelect, onColors }: {
  token?: string
  revision: string
  selection: { id: string | null; locate: boolean; version: number }
  onSelect: (selection: Selection) => void
  onColors: (colors: Palette) => void
}) {
  const root = useRef<HTMLElement>(null)
  const menu = useRef<HTMLDetailsElement>(null)
  const [hint, setHint] = useState('')

  useEffect(() => {
    const element = root.current
    const select = (event: Event) => {
      if (menu.current) menu.current.open = false
      onSelect((event as CustomEvent<Selection>).detail)
    }
    const colors = (event: Event) => onColors((event as CustomEvent<Palette>).detail)
    const dismiss = (event: PointerEvent) => {
      if (menu.current && !menu.current.contains(event.target as Node)) menu.current.open = false
    }
    element?.addEventListener('pca-select', select)
    element?.addEventListener('pca-colors', colors)
    document.addEventListener('pointerdown', dismiss)
    return () => {
      element?.removeEventListener('pca-select', select)
      element?.removeEventListener('pca-colors', colors)
      document.removeEventListener('pointerdown', dismiss)
    }
  }, [onSelect, onColors])

  useEffect(() => {
    if (token) void import('../../feature-map.js').then(chart => chart.refreshFeatureMap(token))
  }, [token, revision])

  useEffect(() => {
    if (!token) return
    void import('../../feature-map.js').then(chart => {
      chart.selectFeaturePerson(selection.id)
      if (selection.locate && selection.id) chart.focusFeaturePerson(selection.id)
    })
  }, [selection, token])

  return <section ref={root} className="feature-surface" aria-labelledby="pca-title">
    <div className="surface-heading">
      <div><h2 id="pca-title"><ChartScatter />Palm features</h2><p id="pca-count" className="muted" /></div>
      <div id="pca-tools" className="plot-tools" hidden>
        <details ref={menu} onKeyDown={event => {
          if (event.key === 'Escape' && menu.current) {
            menu.current.open = false
            menu.current.querySelector('summary')?.focus()
          }
        }}>
          <summary className="button"><ListFilter />Legend</summary>
          <div className="pca-key"><div id="pca-legend" className="pca-legend" aria-label="Legend" /></div>
        </details>
        <div className="zoom-tools">
          <button id="pca-zoom-out" className="button icon-button" aria-label="Zoom out"><Minus /></button>
          <button id="pca-zoom-in" className="button icon-button" aria-label="Zoom in"><Plus /></button>
          <button id="pca-reset" className="button icon-button" aria-label="Reset"><Scan /></button>
        </div>
      </div>
    </div>
    <div id="pca-status" className="plot-empty" role="status"><ChartScatter /><span>Loading chart…</span></div>
    <div id="pca-content" hidden>
      <div id="pca-plot" className="pca-plot" role="group" tabIndex={0} aria-label="Palm feature plot" aria-describedby="pca-instructions"
        onPointerOver={event => setHint((event.target as HTMLElement).dataset.label || '')}
        onPointerLeave={() => setHint('')} onFocus={event => setHint(event.target.dataset.label || '')} onBlur={() => setHint('')}>
        <div id="pca-grid" aria-hidden="true" /><div id="pca-points" />
        {hint && <div className="plot-hint">{hint}</div>}
      </div>
      <div className="plot-footer">
        <div className="pca-symbols"><span><i />Samples</span><span><Star />Mean</span><span><Diamond />Query</span></div>
        <div className="pca-axes"><span id="pca-pc1" /><span id="pca-pc2" /></div>
        <p id="pca-query" className="sr-only" aria-live="polite" /><p id="pca-instructions" className="sr-only">Scroll to zoom. Drag to pan. Select a point to find a profile.</p>
      </div>
    </div>
  </section>
}
