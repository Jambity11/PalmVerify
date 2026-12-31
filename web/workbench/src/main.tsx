import { useCallback, useEffect, useRef, useState } from 'react'
import type { CSSProperties, FormEvent, ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import * as Dialog from '@radix-ui/react-dialog'
import { ArrowUpRight, Check, ChevronLeft, ChevronRight, CircleCheck, Clock3, History as HistoryIcon,
  Maximize2, Minimize2, Plus, ScanLine, Search, Smartphone, Users, X, Settings2, Activity, CircleAlert, Sun, Moon } from 'lucide-react'
import { FeatureMap } from './FeatureMap'
import { enrollmentPose } from '../../session.js'
import { handName, request, scoreText, subscribe, timeText } from './studio'
import type { Person, Result, Side, Snapshot } from './studio'
import type { Palette } from './FeatureMap'
import './style.css'

type Panel = { kind: 'device' | 'diagnostics' | 'new' } | { kind: 'person'; id: string }

function ThemeToggle() {
  const [dark, setDark] = useState(() => document.documentElement.dataset.theme === 'dark')
  const label = dark ? 'Use light theme' : 'Use dark theme'
  function toggle() {
    const theme = dark ? 'light' : 'dark'
    document.documentElement.dataset.theme = theme
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', dark ? '#e9edf4' : '#101622')
    try { localStorage.setItem('palmverify-appearance', theme) } catch { /* Session-only preference */ }
    setDark(!dark)
  }
  return <button className="button theme-toggle" type="button" aria-label={label} title={label} onClick={toggle}>
    {dark ? <Sun /> : <Moon />}
  </button>
}
const sides: Side[] = ['left', 'right']
const avatarColors = ['#355ead', '#237461', '#995824', '#7950a6']

function Avatar({ name, id, token, hasAvatar, color, large = false }: {
  name: string; id?: string; token?: string; hasAvatar?: boolean; color?: string; large?: boolean
}) {
  const [photo, setPhoto] = useState<{ id: string; url: string }>()
  useEffect(() => {
    if (!id || !token || !hasAvatar) return
    const abort = new AbortController()
    let objectUrl: string | undefined
    fetch(`/api/people/${id}/avatar`, { headers: { Authorization: `Bearer ${token}` }, signal: abort.signal })
      .then(response => { if (response.ok) return response.blob() })
      .then(blob => {
        if (!blob || abort.signal.aborted) return
        objectUrl = URL.createObjectURL(blob)
        setPhoto({ id, url: objectUrl })
      }).catch(() => {})
    return () => {
      abort.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [id, token, hasAvatar])
  const initial = name.match(/^MPD (\d+)$/)?.[1] || Array.from(name.trim())[0]?.toUpperCase() || 'P'
  const colorIndex = Array.from(name).reduce((sum, letter) => sum + (letter.codePointAt(0) ?? 0), 0) % avatarColors.length
  return <span aria-hidden="true" className={`person-avatar${large ? ' avatar-large' : ''}`}
    data-code={initial.length === 3} style={{ '--identity': color ?? avatarColors[colorIndex] } as CSSProperties}>
    {hasAvatar && photo && photo.id === id ? <img src={photo.url} alt="" /> : initial}
  </span>
}

function PairCode({ url, token }: { url: string; token: string }) {
  const [image, setImage] = useState<{ url: string; src: string }>()
  const [error, setError] = useState('')
  useEffect(() => {
    const abort = new AbortController()
    let objectUrl: string | undefined
    setError('')
    fetch('/api/studio/qr', {
      method: 'POST', signal: abort.signal,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
      body: JSON.stringify({ url }),
    }).then(response => {
      if (!response.ok) throw new Error('Could not generate QR code.')
      return response.blob()
    }).then(blob => {
      if (abort.signal.aborted) return
      objectUrl = URL.createObjectURL(blob)
      setImage({ url, src: objectUrl })
    }).catch(() => { if (!abort.signal.aborted) setError('QR code unavailable. Check the server.') })
    return () => {
      abort.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [url, token])
  return <div className="qr-frame">{image?.url === url ? <img src={image.src} alt="Pairing QR code" /> : <span role="status">{error || 'Generating QR code…'}</span>}</div>
}

function ResultSummary({ state, token, colors, diagnostics }: {
  state: Snapshot; token: string; colors: Palette; diagnostics: ReactNode
}) {
  const result = state.latest
  if (state.busy || !result) return <div className="waiting">
    <h3>{state.busy ? 'Identifying' : 'Ready to scan'}</h3>
    <p>{state.busy ? 'Processing captured photos…' : 'Hold still for auto scan or tap the shutter in manual mode.'}</p>
  </div>
  const known = result.status === 'matched' || result.status === 'enrolled'
  const heading = result.status === 'retry' ? 'Retake needed' : result.status === 'empty' ? 'No templates' : 'No match'
  const score = result.score
  const threshold = result.threshold ?? state.threshold
  return <>
    <div className="result-body">
      {known && result.name ? <Avatar token={token} name={result.name} id={result.id} color={colors.get(result.id ?? '')} hasAvatar={result.has_avatar} large /> : <CircleAlert />}
      <div className="min-w-0"><h3>{known ? result.name : heading}</h3>
        {known ? <p className="match-label"><CircleCheck />{result.status === 'matched' ? 'Match found' : 'Enrolled'}<span className="side-tag">{handName(result.side)}</span></p> :
          <p>{result.message || (result.status === 'empty' ? 'Add a profile under People.' : 'The best score fell below the threshold.')}</p>}</div>
    </div>
    {score !== undefined && <div className="result-score">
      <div className="score-label"><span>{known ? 'Score' : 'Top score'} <strong>{scoreText(score)}</strong></span><span>Threshold {scoreText(threshold)}</span></div>
      <div className="candidate-track" aria-hidden="true"><i style={{ width: `${Math.max(0, Math.min(100, (score + 1) * 50))}%` }} /><b style={{ left: `${(threshold + 1) * 50}%` }} /></div>
    </div>}
    <div className="result-meta"><span><Clock3 />{timeText(result.timestamp)}</span>
      {result.server_ms !== undefined && <span><Activity />{Math.round(result.server_ms)} ms</span>}
      {diagnostics}
    </div>
  </>
}

function History({ history }: { history: Snapshot['history'] }) {
  return <section className="history" aria-labelledby="history-title">
    <div className="surface-heading"><h2 id="history-title"><HistoryIcon />Recent scans<span className="count">{history.length}</span></h2></div>
    {history.length ? <table>
      <thead><tr><th scope="col">Time</th><th scope="col">Result</th><th scope="col">Hand</th><th scope="col">Score</th></tr></thead>
      <tbody>{history.map(item => <tr key={item.capture_id}>
        <td><time dateTime={item.timestamp}>{timeText(item.timestamp)}</time></td>
        <td><span className={`status-dot ${item.status === 'matched' ? 'online' : 'pending'}`} />{item.name || 'No match'}</td>
        <td>{item.side ? <span className="side-tag">{handName(item.side)}</span> : '—'}</td>
        <td><strong className="history-score" data-match={item.status === 'matched'}>{scoreText(item.score)}</strong></td>
      </tr>)}</tbody>
    </table> : <div className="empty-history">
      <img src="/assets/brand/palm-history.webp" alt="" width="144" height="96" />
      <h3>No scans yet</h3><p className="muted">Scan a palm to see the name, hand and score.</p>
    </div>}
  </section>
}

function People({ people, token, selected, colors, busy, onSelect, onOpen }: {
  people: Person[]; token?: string; selected: string | null; colors: Palette; busy: boolean
  onSelect: (id: string | null) => void; onOpen: (panel: Panel) => void
}) {
  const [page, setPage] = useState(0)
  const [search, setSearch] = useState('')
  const size = 5
  const filtered = people.filter(person => person.name.toLowerCase().includes(search.trim().toLowerCase()))
  const lastPage = Math.max(0, Math.ceil(filtered.length / size) - 1)
  const current = Math.min(page, lastPage)
  const selectedIndex = people.findIndex(person => person.id === selected)
  useEffect(() => {
    if (selectedIndex >= 0) {
      setSearch('')
      setPage(Math.floor(selectedIndex / size))
    }
  }, [selectedIndex, selected])
  return <section className="people" aria-labelledby="people-title">
    <div className="surface-heading"><h2 id="people-title"><Users />People<span className="count">{people.length}</span></h2>
      <div className="people-tools">
        <label className="search"><Search /><input type="search" aria-label="Search" value={search} placeholder="Search by name" onChange={event => {
          setSearch(event.target.value); setPage(0)
        }} /></label>
        <button className="button primary" disabled={!token || busy} onClick={() => onOpen({ kind: 'new' })}><Plus />Add person</button>
      </div></div>
    {filtered.length > 0 ? <>
      <div className="person-row person-head" aria-hidden="true"><span>Name</span><span>Left</span><span>Right</span><span>Actions</span></div>
      <ul className="people-list">{filtered.slice(current * size, (current + 1) * size).map(person => <li key={person.id} className={`person-row ${person.id === selected ? 'selected-person' : ''}`}>
        <button className="person-select" aria-pressed={person.id === selected} onClick={() => onSelect(person.id === selected ? null : person.id)}>
          <Avatar name={person.name} id={person.id} token={token} hasAvatar={person.has_avatar} color={colors.get(person.id)} />
          <span className="person-name">{person.name}</span>
        </button>
        {sides.map(side => <span key={side} className="hand-label" data-recorded={person.sides.includes(side)}>
          <span className="sr-only">{handName(side)}</span>{person.fused_sides?.includes(side) ? 'Mean only' : person.sides.includes(side) ? <><Check />Enrolled</> :
            person.outdated_sides?.includes(side) ? 'Update' : 'Empty'}</span>)}
        <button className="button quiet manage-button" aria-label={`Manage ${person.name}`} onClick={() => onOpen({ kind: 'person', id: person.id })}>Manage<ChevronRight /></button>
      </li>)}</ul>
    </> : <p className="empty-cell">{search ? 'No matching profiles.' : 'Select Add person to enroll your first palm.'}</p>}
    {lastPage > 0 && <div className="pagination">
      <span className="muted">{current * size + 1}–{Math.min(filtered.length, (current + 1) * size)} of {filtered.length} people</span>
      <button className="button icon-button" aria-label="Previous" disabled={!current} onClick={() => setPage(current - 1)}><ChevronLeft /></button>
      <span>{current + 1} / {lastPage + 1}</span><button className="button icon-button" aria-label="Next" disabled={current === lastPage} onClick={() => setPage(current + 1)}><ChevronRight /></button></div>}
  </section>
}

function Enrollment({ state, disabled, onRetake, onCancel, diagnostics }: {
  state: Snapshot; disabled: boolean; onRetake: (id: string) => void; onCancel: () => void; diagnostics: ReactNode
}) {
  if (state.task.mode !== 'enroll') return null
  const slots = [0, 1, 2]
  const waiting = slots.filter(i => !state.processing.includes(i) && !state.samples.some(s => s.slot === i))
  const next = waiting.find(i => !state.retakes[i]) ?? waiting[0]
  const hint = next === undefined ? 'Checking all three photos.'
    : !state.phone_connected ? 'Connect a phone to continue.'
    : state.retakes[next] ? `Retake photo ${next + 1}. ${state.retakes[next]}`
    : `${enrollmentPose(next)}, take photo ${next + 1}. `
  return <>
    <div className="enroll-status"><div><h3>{state.task.name}<span className="side-tag">{handName(state.task.side)}</span></h3>
      <p className="muted">{hint}</p></div>
      <strong>{state.samples.length} / 3</strong></div>
    <div className="samples">{slots.map(index => {
      const sample = state.samples.find(s => s.slot === index)
      return <div className="sample" key={index}>{sample ? <>
        <img src={sample.debug.roi} alt={`Shot ${index + 1} crop`} />
        <button className="button" disabled={disabled} onClick={() => onRetake(sample.id)}>Retake</button>
      </> : state.processing.includes(index) ? 'Processing' : state.retakes[index] ? 'Retake' : `Shot ${index + 1}`}</div>
    })}</div>
    <div className="result-meta"><button className="button quiet" onClick={onCancel}>Cancel</button>{diagnostics}</div>
  </>
}

function Diagnostics({ result, state }: { result: Result | null; state: Snapshot }) {
  const threshold = result?.threshold ?? state.threshold
  return <>
    <dl className="diagnostic-meta">
      <div><dt>Encoder</dt><dd>{state.model === 'mobilenetv2_gdc' ? 'MobileNetV2-GDC' : state.model === 'mobilefacenet' ? 'MobileFaceNet' : state.model}</dd></div>
      <div><dt>Method</dt><dd>{(result?.matching ?? state.matching) === 'max_sample_v1' ? 'Best of three' : 'Mean template'}</dd></div>
      <div><dt>Threshold</dt><dd>{scoreText(threshold)}</dd></div>
    </dl>
    {result?.debug && <><div className="diagnostic-images">
      <figure><img src={result.debug.original} alt="Source image with keypoints and crop" /><figcaption>Input photo</figcaption></figure>
      <figure><img src={result.debug.roi} alt="Cropped palm ROI" /><figcaption>Palm ROI <small>224 × 224</small></figcaption></figure>
    </div><dl className="diagnostic-times">
      <div><dt>Crop</dt><dd>{result.debug.crop_ms} <small>ms</small></dd></div>
      <div><dt>Embedding</dt><dd>{result.debug.embedding_ms} <small>ms</small></dd></div>
      <div><dt>Server time</dt><dd>{result.server_ms ?? '—'} <small>ms</small></dd></div>
    </dl></>}
    <h3 className="dialog-section-title">Candidates</h3>
    {result?.top_k?.length ? result.top_k.map((candidate, index) => <div className="candidate" key={candidate.id}>
      <div><span className="rank">{index + 1}</span><span className="candidate-name">{candidate.name}</span>
        <span className="side-tag">{handName(candidate.side)}</span><strong>{scoreText(candidate.score)}</strong></div>
      {result.matching === 'max_sample_v1' && candidate.sample_count === 1 &&
        <small className="muted">Mean only. Enroll again for per-photo scores.</small>}
      <div className="candidate-track" aria-hidden="true"><i style={{ width: `${Math.max(0, Math.min(100, (candidate.score + 1) * 50))}%` }} /><b title="Threshold" style={{ left: `${(threshold + 1) * 50}%` }} /></div>
      {candidate.sample_scores && <ol className="sample-scores" aria-label="Scores in capture order">
        {candidate.sample_scores.map((score, i) => {
          const best = i + 1 === candidate.best_sample
          return <li key={i} data-best={best}>
            <span>Shot {i + 1}{best && ' Best'}</span><b>{scoreText(score)}</b>
          </li>
        })}
      </ol>}
    </div>) : <p className="muted">Candidates appear after a scan.</p>}
  </>
}

function App() {
  const [state, setState] = useState<Snapshot>()
  const [token, setToken] = useState<string>()
  const [connection, setConnection] = useState('Connecting to server…')
  const [connected, setConnected] = useState(false)
  const [panel, setPanel] = useState<Panel | null>(null)
  // Radix keeps the last panel mounted until its exit animation completes.
  const [panelOpen, setPanelOpen] = useState(false)
  const [colors, setColors] = useState<Palette>(new Map())
  const [demo, setDemo] = useState(false)
  const [pending, setPending] = useState(false)
  const [problem, setProblem] = useState('')
  const [notice, setNotice] = useState('')
  const [selection, setSelection] = useState<{ id: string | null; locate: boolean; version: number }>({ id: null, locate: false, version: 0 })
  const trigger = useRef<HTMLElement | null>(null)
  const applyState = useCallback((next: Snapshot) => setState(previous => previous && previous.sequence > next.sequence ? previous : next), [])
  const select = useCallback((id: string | null, locate: boolean) => setSelection(previous => ({ id, locate, version: previous.version + 1 })), [])
  const onPlotSelect = useCallback(({ personId, locate }: { personId: string | null; locate: boolean }) => select(personId, locate), [select])

  useEffect(() => {
    const abort = new AbortController()
    let channel: ReturnType<typeof subscribe> | undefined
    request<{ controller_token: string; state: Snapshot }>('/api/studio/bootstrap', undefined, { signal: abort.signal })
      .then(bootstrap => {
        if (abort.signal.aborted) return
        setToken(bootstrap.controller_token)
        applyState(bootstrap.state)
        channel = subscribe(bootstrap.controller_token, applyState, (online, message, terminal) => {
          setConnected(online)
          setConnection(online ? '' : terminal ? 'Session expired. Refresh the console.' : message)
        })
      }).catch((error: Error) => { if (!abort.signal.aborted) setConnection(error.message) })
    return () => { abort.abort(); channel?.close() }
  }, [applyState])

  function openPanel(next: Panel) {
    trigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setProblem('')
    setNotice('')
    setPanel(next)
    setPanelOpen(true)
  }

  async function act(action: () => Promise<unknown>, close = false) {
    if (pending) return
    setPending(true); setProblem(''); setNotice('')
    try { await action(); if (close) setPanelOpen(false) }
    catch (error) { setProblem(error instanceof Error ? error.message : 'Please try again.') }
    finally { setPending(false) }
  }

  function enroll(side: Side, person?: Person, form?: FormData) {
    if (!state || state.busy) return
    if (state.task.mode === 'enroll' && !confirm('Switch tasks and discard unsaved samples?')) return
    const data = form ?? new FormData()
    data.set('side', side)
    if (person) {
      data.set('person_id', person.id)
      data.set('replace', String(person.sides.includes(side) || Boolean(person.outdated_sides?.includes(side))))
    }
    if (form && !(form.get('avatar') as File | null)?.size) data.delete('avatar')
    void act(async () => applyState(await request<Snapshot>('/api/studio/enrollment', token, { method: 'POST', body: data })), true)
  }

  function createPerson(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    enroll(data.get('side') as Side, undefined, data)
  }

  function cancelEnrollment() {
    if (state?.task.mode === 'enroll' && !confirm('Stop and discard unsaved samples?')) return
    void act(async () => applyState(await request<Snapshot>('/api/studio/identify-mode', token, { method: 'POST' })))
  }

  const person = panel?.kind === 'person' ? state?.people.find(item => item.id === panel.id) : undefined
  const title = panel?.kind === 'device' ? 'Devices' : panel?.kind === 'diagnostics' ? 'Diagnostics' : panel?.kind === 'new' ? 'Add person' : 'Profile'
  const blocked = !connected || pending || Boolean(state?.busy)
  const showPair = state && token && !state.phone_connected && state.task.mode === 'identify' && !state.busy
  const tunnel = state?.tunnel.status
  const issue = tunnel === 'error' || tunnel === 'stopped'
  const pairing = connected && state?.phone_url && !issue && tunnel !== 'starting'
  const channelText = !connected ? 'Connecting' : state?.phone_connected ? 'Connected' : issue ? 'Tunnel error' : tunnel === 'starting' ? 'Connecting' : tunnel === 'connected' ? 'Tunnel online' : 'Waiting'
  const effectiveSelection = state?.people.some(person => person.id === selection.id) ? selection.id : null
  const enrolling = state?.task.mode === 'enroll'
  const diagnostics = state?.latest && !state.busy && !showPair &&
    <button className="button quiet diagnostic-trigger" onClick={() => openPanel({ kind: 'diagnostics' })}>Diagnostics <ArrowUpRight /></button>
  const plotChange = `${state?.latest?.capture_id ?? ''}:${JSON.stringify(state?.people ?? [])}`
  let panelBody: ReactNode
  if (state && token && panel?.kind === 'device') {
    panelBody = <div className="device-content">
      {pairing && state.phone_url && !state.phone_connected && <PairCode url={state.phone_url} token={token} />}
      <p className="muted">{state.phone_connected ? 'Disconnect the active scanner before switching.' :
        pairing ? 'Only pair trusted phones. They can manage profiles.' : state.phone_url ? 'Wait for the tunnel to connect.' : 'Enter an HTTPS URL to generate a pairing code.'}</p>
      <p className="connection-detail" data-status={state.tunnel.status}>{state.tunnel.message}</p>
      {pairing && state.phone_url && !state.phone_connected && <a className="pair-link" href={state.phone_url} target="_blank" rel="noopener noreferrer">{state.public_url}/scan <ArrowUpRight /></a>}
      <div className="flex flex-wrap gap-2">
        {pairing && !state.phone_connected && <button className="button" onClick={() => void act(async () => {
          await navigator.clipboard.writeText(state.phone_url!)
          setNotice('Link copied.')
        })}>Copy link</button>}
        {connected && !state.phone_connected && <a className="button" href={state.local_scanner_url} target="_blank" rel="noopener noreferrer">Use webcam</a>}
        <button className="button danger" disabled={pending || !connected} onClick={() => {
          if (confirm('Disconnect and issue a new code? Pending samples will be lost.')) void act(() => request('/api/studio/unpair', token, { method: 'POST' }))
        }}>{state.phone_connected ? 'Pair again' : 'Reset code'}</button>
      </div>
      <form className="settings-form" onSubmit={event => {
        event.preventDefault()
        const publicUrl = new FormData(event.currentTarget).get('public_url')
        void act(async () => applyState(await request<Snapshot>('/api/studio/connection', token, { method: 'POST', body: { public_url: publicUrl } })))
      }}><label htmlFor="public-url">HTTPS URL</label><input id="public-url" name="public_url" type="url" defaultValue={state.public_url ?? ''} key={state.public_url} required placeholder="https://palm.example.com" />
        <button className="button" disabled={pending}>Update</button></form>
    </div>
  } else if (state && panel?.kind === 'diagnostics') {
    panelBody = <Diagnostics state={state} result={state.latest} />
  } else if (state && panel?.kind === 'new') {
    panelBody = <form className="person-form" onSubmit={createPerson}>
      <div><label htmlFor="person-name">Name or nickname</label><input id="person-name" name="name" maxLength={40} required autoComplete="off" placeholder="Enter a name" /></div>
      <div><label htmlFor="avatar">Upload <small>Optional</small></label><input id="avatar" name="avatar" type="file" accept="image/jpeg,image/png,image/webp" />
        <p className="muted">Your initial is the default avatar.</p></div>
      <fieldset><legend>Choose hand</legend><div className="side-options">{sides.map(side => <label key={side}><input type="radio" name="side" value={side} required />{handName(side)}</label>)}</div></fieldset>
      <button className="button primary" disabled={blocked}>Start enrollment</button>
    </form>
  } else if (panel?.kind === 'person') {
    panelBody = person ? <div className="person-detail">
      <div className="profile-heading"><Avatar id={person.id} name={person.name} hasAvatar={person.has_avatar} token={token} color={colors.get(person.id)} large />
        <div><h3>{person.name}</h3><p className="muted">Hands enrolled: {person.sides.length}</p></div></div>
      {Boolean(person.outdated_sides?.length) && <p className="muted">Enroll again for this model. We replace the old template only after all three shots pass.</p>}
      {Boolean(person.fused_sides?.length) && <p className="muted">Mean-only templates still work. Enroll again for per-photo matching.</p>}
      {sides.map(side => {
        const outdated = person.outdated_sides?.includes(side)
        const recorded = person.sides.includes(side) || outdated
        return <div className="hand-action" key={side}><span>{handName(side)} <small>{outdated ? 'Update' : person.fused_sides?.includes(side) ? 'Mean only' : recorded ? 'Enrolled' : 'Empty'}</small></span>
          <button className="button" disabled={blocked} onClick={() => enroll(side, person)}>{recorded ? 'Replace' : 'Enroll'}</button>
          {recorded && <button className="button danger" disabled={blocked} onClick={() => {
            if (confirm(`Delete ${person.name} / ${handName(side)} template?`)) void act(() => request(`/api/people/${person.id}/hands/${side}`, token, { method: 'DELETE' }))
          }}>Delete</button>}</div>
      })}
      <button className="button quiet danger" disabled={blocked} onClick={() => {
        if (confirm(`Delete ${person.name} and all hand data?`)) void act(() => request(`/api/people/${person.id}`, token, { method: 'DELETE' }), true)
      }}>Delete profile</button>
    </div> : <p className="muted">Profile removed.</p>
  }

  return <>
    <header className="topbar"><div className="topbar-inner">
      <div className="brand"><img className="brand-icon" src="/assets/brand/palm-192.png" alt="" width="36" height="36" /><strong>PalmVerify</strong><h1>Palm console</h1></div>
      <div className="header-actions">
        <span className="service"><span className={`status-dot ${connected ? 'online' : 'pending'}`} />{connected ? 'Online' : 'Connecting'}</span>
        <ThemeToggle />
        <button className="button" disabled={!state} onClick={() => openPanel({ kind: 'device' })}><Smartphone />Devices</button>
        <button className="button" aria-pressed={demo} onClick={() => setDemo(!demo)}>{demo ? <Minimize2 /> : <Maximize2 />}{demo ? 'Exit' : 'Present'}</button>
      </div>
    </div></header>
    <main className={`workspace${demo ? ' demo-view' : ''}`}>
      {connection && <div className="notice" role="status">{connection}<button className="button quiet" onClick={() => location.reload()}>Refresh</button></div>}
      {!panelOpen && problem && <p className="notice error" role="alert">{problem}</p>}
      <div className="work-grid">
        <div className="workflow-surface surface">
          <section className={`result-surface${enrolling ? ' enrolling' : ''}`} aria-labelledby="result-title">
            {!enrolling && <img className="palm-visual" src="/assets/brand/palm-scan.webp" alt="" />}
            <div className="surface-heading"><h2 id="result-title"><ScanLine />{enrolling ? 'Enroll palm' : 'Identify'}</h2>
              <button className="channel" disabled={!state} onClick={() => openPanel({ kind: 'device' })}>
                <span className={`status-dot ${connected && (state?.phone_connected || tunnel === 'connected') ? 'online' : 'pending'}`} />{channelText}<ChevronRight />
              </button>
            </div>
            <div className="result-content" aria-live="polite">
              {state && token ? enrolling ? <Enrollment state={state} disabled={blocked} diagnostics={state.phone_connected ? diagnostics :
                <button className="button quiet" onClick={() => openPanel({ kind: 'device' })}>Pair device</button>}
                onRetake={id => void act(() => request(`/api/studio/samples/${id}`, token, { method: 'DELETE' }))} onCancel={cancelEnrollment} /> : showPair ?
                <div className="pair-inline">
                  {pairing && state.phone_url ? <>
                    <h3>Scan to pair</h3>
                    <PairCode url={state.phone_url} token={token} />
                    <p>Only pair trusted devices. They can manage profiles.</p>
                  </> : <div className="waiting">
                    <h3>{issue ? 'Tunnel offline' : tunnel === 'starting' ? 'Connecting' : 'Pair device'}</h3>
                    <p>{issue ? 'Check network and proxy settings before scanning.' : tunnel === 'starting' ? 'The QR code appears when connected.' : 'Set a mobile URL or use a webcam.'}</p>
                    <button className="button" onClick={() => openPanel({ kind: 'device' })}><Settings2 />Settings</button>
                  </div>}
                </div> : <ResultSummary state={state} token={token} colors={colors} diagnostics={diagnostics} /> :
                <p>Connecting to server…</p>}
            </div>
          </section>
          <History history={state?.history ?? []} />
        </div>
        <div className="surface analysis-surface">
          <FeatureMap token={token} revision={plotChange} selection={selection} onSelect={onPlotSelect} onColors={setColors} />
          <People people={state?.people ?? []} token={token} colors={colors} selected={effectiveSelection} busy={blocked} onSelect={id => select(id, true)} onOpen={openPanel} />
        </div>
      </div>
    </main>
    <Dialog.Root open={panelOpen} onOpenChange={open => { if (!open) { setPanelOpen(false); setProblem(''); setNotice('') } }}>
      <Dialog.Portal><Dialog.Overlay className="drawer-overlay" />
        <Dialog.Content className="drawer" aria-describedby={undefined} onCloseAutoFocus={event => {
          if (trigger.current?.isConnected) { event.preventDefault(); trigger.current.focus() }
        }}>
          <div className="drawer-heading"><Dialog.Title>
            {panel?.kind === 'device' ? <Smartphone /> : panel?.kind === 'diagnostics' ? <Activity /> : <Users />}
            {title}
          </Dialog.Title><Dialog.Close className="button icon-button" aria-label="Close"><X /></Dialog.Close></div>
          <div className="drawer-body">{panelBody}{problem && <p className="notice error" role="alert">{problem}</p>}{notice && <p className="notice" role="status">{notice}</p>}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  </>
}

createRoot(document.getElementById('root')!).render(<App />)
