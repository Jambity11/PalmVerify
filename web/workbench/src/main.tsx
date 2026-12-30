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
  const label = dark ? '切换到浅色模式' : '切换到深色模式'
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
  const initial = name.match(/^MPD (\d+)$/)?.[1] || Array.from(name.trim())[0]?.toUpperCase() || '掌'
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
      if (!response.ok) throw new Error('二维码生成失败。')
      return response.blob()
    }).then(blob => {
      if (abort.signal.aborted) return
      objectUrl = URL.createObjectURL(blob)
      setImage({ url, src: objectUrl })
    }).catch(() => { if (!abort.signal.aborted) setError('二维码生成失败，请检查后端连接。') })
    return () => {
      abort.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [url, token])
  return <div className="qr-frame">{image?.url === url ? <img src={image.src} alt="手机配对二维码" /> : <span role="status">{error || '生成二维码…'}</span>}</div>
}

function ResultSummary({ state, token, colors, diagnostics }: {
  state: Snapshot; token: string; colors: Palette; diagnostics: ReactNode
}) {
  const result = state.latest
  if (state.busy || !result) return <div className="waiting">
    <h3>{state.busy ? '正在识别掌纹' : '等待拍摄'}</h3>
    <p>{state.busy ? '正在处理本次采集的照片…' : '掌心对准镜头，稳住后自动识别。手动模式下请点拍摄。'}</p>
  </div>
  const known = result.status === 'matched' || result.status === 'enrolled'
  const heading = result.status === 'retry' ? '需要重拍' : result.status === 'empty' ? '暂无掌纹模板' : '未匹配到人员'
  const score = result.score
  const threshold = result.threshold ?? state.threshold
  return <>
    <div className="result-body">
      {known && result.name ? <Avatar token={token} name={result.name} id={result.id} color={colors.get(result.id ?? '')} hasAvatar={result.has_avatar} large /> : <CircleAlert />}
      <div className="min-w-0"><h3>{known ? result.name : heading}</h3>
        {known ? <p className="match-label"><CircleCheck />{result.status === 'matched' ? '识别成功' : '录入完成'}<span className="side-tag">{handName(result.side)}</span></p> :
          <p>{result.message || (result.status === 'empty' ? '从人员库录入第一位成员。' : '本次匹配分未达到识别阈值。')}</p>}</div>
    </div>
    {score !== undefined && <div className="result-score">
      <div className="score-label"><span>{known ? '匹配分' : '最高分'} <strong>{scoreText(score)}</strong></span><span>阈值 {scoreText(threshold)}</span></div>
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
    <div className="surface-heading"><h2 id="history-title"><HistoryIcon />识别记录<span className="count">{history.length} 条</span></h2></div>
    {history.length ? <table>
      <thead><tr><th scope="col">时间</th><th scope="col">结果</th><th scope="col">手别</th><th scope="col">匹配分</th></tr></thead>
      <tbody>{history.map(item => <tr key={item.capture_id}>
        <td><time dateTime={item.timestamp}>{timeText(item.timestamp)}</time></td>
        <td><span className={`status-dot ${item.status === 'matched' ? 'online' : 'pending'}`} />{item.name || '未匹配'}</td>
        <td>{item.side ? <span className="side-tag">{handName(item.side)}</span> : '—'}</td>
        <td><strong className="history-score" data-match={item.status === 'matched'}>{scoreText(item.score)}</strong></td>
      </tr>)}</tbody>
    </table> : <div className="empty-history">
      <img src="/assets/brand/palm-history.webp" alt="" width="144" height="96" />
      <h3>暂无识别记录</h3><p className="muted">完成刷掌后，这里会显示姓名、手别和匹配分。</p>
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
    <div className="surface-heading"><h2 id="people-title"><Users />人员库<span className="count">{people.length}</span></h2>
      <div className="people-tools">
        <label className="search"><Search /><input type="search" aria-label="搜索人员" value={search} placeholder="搜索姓名" onChange={event => {
          setSearch(event.target.value); setPage(0)
        }} /></label>
        <button className="button primary" disabled={!token || busy} onClick={() => onOpen({ kind: 'new' })}><Plus />录入人物</button>
      </div></div>
    {filtered.length > 0 ? <>
      <div className="person-row person-head" aria-hidden="true"><span>姓名</span><span>左手</span><span>右手</span><span>操作</span></div>
      <ul className="people-list">{filtered.slice(current * size, (current + 1) * size).map(person => <li key={person.id} className={`person-row ${person.id === selected ? 'selected-person' : ''}`}>
        <button className="person-select" aria-pressed={person.id === selected} onClick={() => onSelect(person.id === selected ? null : person.id)}>
          <Avatar name={person.name} id={person.id} token={token} hasAvatar={person.has_avatar} color={colors.get(person.id)} />
          <span className="person-name">{person.name}</span>
        </button>
        {sides.map(side => <span key={side} className="hand-label" data-recorded={person.sides.includes(side)}>
          <span className="sr-only">{handName(side)}</span>{person.fused_sides?.includes(side) ? '仅均值' : person.sides.includes(side) ? <><Check />已录入</> :
            person.outdated_sides?.includes(side) ? '需重录' : '待录入'}</span>)}
        <button className="button quiet manage-button" aria-label={`管理 ${person.name}`} onClick={() => onOpen({ kind: 'person', id: person.id })}>管理<ChevronRight /></button>
      </li>)}</ul>
    </> : <p className="empty-cell">{search ? '没有找到对应的人员。' : '点击「录入人物」添加第一份掌纹档案。'}</p>}
    {lastPage > 0 && <div className="pagination">
      <span className="muted">第 {current * size + 1}–{Math.min(filtered.length, (current + 1) * size)} 位，共 {filtered.length} 人</span>
      <button className="button icon-button" aria-label="上一页" disabled={!current} onClick={() => setPage(current - 1)}><ChevronLeft /></button>
      <span>{current + 1} / {lastPage + 1}</span><button className="button icon-button" aria-label="下一页" disabled={current === lastPage} onClick={() => setPage(current + 1)}><ChevronRight /></button></div>}
  </section>
}

function Enrollment({ state, disabled, onRetake, onCancel, diagnostics }: {
  state: Snapshot; disabled: boolean; onRetake: (id: string) => void; onCancel: () => void; diagnostics: ReactNode
}) {
  if (state.task.mode !== 'enroll') return null
  const slots = [0, 1, 2]
  const waiting = slots.filter(i => !state.processing.includes(i) && !state.samples.some(s => s.slot === i))
  const next = waiting.find(i => !state.retakes[i]) ?? waiting[0]
  const hint = next === undefined ? '三张照片已收到，正在处理并校验掌纹。'
    : !state.phone_connected ? '连接手机后继续采集。'
    : state.retakes[next] ? `请补拍第 ${next + 1} 张。${state.retakes[next]}`
    : `${enrollmentPose(next)}，点击快门拍摄第 ${next + 1} 张。`
  return <>
    <div className="enroll-status"><div><h3>{state.task.name}<span className="side-tag">{handName(state.task.side)}</span></h3>
      <p className="muted">{hint}</p></div>
      <strong>{state.samples.length} / 3</strong></div>
    <div className="samples">{slots.map(index => {
      const sample = state.samples.find(s => s.slot === index)
      return <div className="sample" key={index}>{sample ? <>
        <img src={sample.debug.roi} alt={`第 ${index + 1} 张掌心`} />
        <button className="button" disabled={disabled} onClick={() => onRetake(sample.id)}>重拍</button>
      </> : state.processing.includes(index) ? '处理中' : state.retakes[index] ? '需补拍' : `第 ${index + 1} 张`}</div>
    })}</div>
    <div className="result-meta"><button className="button quiet" onClick={onCancel}>取消采集</button>{diagnostics}</div>
  </>
}

function Diagnostics({ result, state }: { result: Result | null; state: Snapshot }) {
  const threshold = result?.threshold ?? state.threshold
  return <>
    <dl className="diagnostic-meta">
      <div><dt>特征模型</dt><dd>{state.model === 'mobilenetv2_gdc' ? 'MobileNetV2-GDC' : state.model === 'mobilefacenet' ? 'MobileFaceNet' : state.model}</dd></div>
      <div><dt>匹配方式</dt><dd>{(result?.matching ?? state.matching) === 'max_sample_v1' ? '逐张取最高' : '平均模板'}</dd></div>
      <div><dt>识别阈值</dt><dd>{scoreText(threshold)}</dd></div>
    </dl>
    {result?.debug && <><div className="diagnostic-images">
      <figure><img src={result.debug.original} alt="后端标注关键点与裁剪范围的原图" /><figcaption>上传原图</figcaption></figure>
      <figure><img src={result.debug.roi} alt="后端裁出的掌心 ROI" /><figcaption>掌心 ROI <small>224 × 224</small></figcaption></figure>
    </div><dl className="diagnostic-times">
      <div><dt>裁剪</dt><dd>{result.debug.crop_ms} <small>ms</small></dd></div>
      <div><dt>特征提取</dt><dd>{result.debug.embedding_ms} <small>ms</small></dd></div>
      <div><dt>后端总耗时</dt><dd>{result.server_ms ?? '—'} <small>ms</small></dd></div>
    </dl></>}
    <h3 className="dialog-section-title">候选分数</h3>
    {result?.top_k?.length ? result.top_k.map((candidate, index) => <div className="candidate" key={candidate.id}>
      <div><span className="rank">{index + 1}</span><span className="candidate-name">{candidate.name}</span>
        <span className="side-tag">{handName(candidate.side)}</span><strong>{scoreText(candidate.score)}</strong></div>
      {result.matching === 'max_sample_v1' && candidate.sample_count === 1 &&
        <small className="muted">旧版融合模板，重录后可逐张匹配</small>}
      <div className="candidate-track" aria-hidden="true"><i style={{ width: `${Math.max(0, Math.min(100, (candidate.score + 1) * 50))}%` }} /><b title="识别阈值" style={{ left: `${(threshold + 1) * 50}%` }} /></div>
      {candidate.sample_scores && <ol className="sample-scores" aria-label="按录入顺序列出相似度">
        {candidate.sample_scores.map((score, i) => {
          const best = i + 1 === candidate.best_sample
          return <li key={i} data-best={best}>
            <span>第 {i + 1} 张{best && ' 最高'}</span><b>{scoreText(score)}</b>
          </li>
        })}
      </ol>}
    </div>) : <p className="muted">产生可比较的识别结果后显示候选人。</p>}
  </>
}

function App() {
  const [state, setState] = useState<Snapshot>()
  const [token, setToken] = useState<string>()
  const [connection, setConnection] = useState('正在连接本地服务…')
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
          setConnection(online ? '' : terminal ? '会话已过期，请刷新工作台。' : message)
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
    catch (error) { setProblem(error instanceof Error ? error.message : '操作未完成，请重试。') }
    finally { setPending(false) }
  }

  function enroll(side: Side, person?: Person, form?: FormData) {
    if (!state || state.busy) return
    if (state.task.mode === 'enroll' && !confirm('切换任务会清空未保存的样本。继续录入？')) return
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
    if (state?.task.mode === 'enroll' && !confirm('结束采集并清空未保存的样本？')) return
    void act(async () => applyState(await request<Snapshot>('/api/studio/identify-mode', token, { method: 'POST' })))
  }

  const person = panel?.kind === 'person' ? state?.people.find(item => item.id === panel.id) : undefined
  const title = panel?.kind === 'device' ? '设备连接' : panel?.kind === 'diagnostics' ? '识别诊断' : panel?.kind === 'new' ? '录入人物' : '人员档案'
  const blocked = !connected || pending || Boolean(state?.busy)
  const showPair = state && token && !state.phone_connected && state.task.mode === 'identify' && !state.busy
  const tunnel = state?.tunnel.status
  const issue = tunnel === 'error' || tunnel === 'stopped'
  const pairing = connected && state?.phone_url && !issue && tunnel !== 'starting'
  const channelText = !connected ? '服务连接中' : state?.phone_connected ? '采集端已连接' : issue ? '通道异常' : tunnel === 'starting' ? '通道连接中' : tunnel === 'connected' ? '通道已连接' : '等待连接'
  const effectiveSelection = state?.people.some(person => person.id === selection.id) ? selection.id : null
  const enrolling = state?.task.mode === 'enroll'
  const diagnostics = state?.latest && !state.busy && !showPair &&
    <button className="button quiet diagnostic-trigger" onClick={() => openPanel({ kind: 'diagnostics' })}>查看诊断 <ArrowUpRight /></button>
  const plotChange = `${state?.latest?.capture_id ?? ''}:${JSON.stringify(state?.people ?? [])}`
  let panelBody: ReactNode
  if (state && token && panel?.kind === 'device') {
    panelBody = <div className="device-content">
      {pairing && state.phone_url && !state.phone_connected && <PairCode url={state.phone_url} token={token} />}
      <p className="muted">{state.phone_connected ? '已有采集端连接。更换设备前请先断开。' :
        pairing ? '仅与可信设备配对，手机可录入、重录和删除人员。' : state.phone_url ? '等待通道就绪后扫码。' : '填写 HTTPS 入口后即可生成手机配对码。'}</p>
      <p className="connection-detail" data-status={state.tunnel.status}>{state.tunnel.message}</p>
      {pairing && state.phone_url && !state.phone_connected && <a className="pair-link" href={state.phone_url} target="_blank" rel="noopener noreferrer">{state.public_url}/scan <ArrowUpRight /></a>}
      <div className="flex flex-wrap gap-2">
        {pairing && !state.phone_connected && <button className="button" onClick={() => void act(async () => {
          await navigator.clipboard.writeText(state.phone_url!)
          setNotice('配对链接已复制。')
        })}>复制配对链接</button>}
        {connected && !state.phone_connected && <a className="button" href={state.local_scanner_url} target="_blank" rel="noopener noreferrer">电脑摄像头采集</a>}
        <button className="button danger" disabled={pending || !connected} onClick={() => {
          if (confirm('断开采集端并生成新二维码？未保存的样本会清空。')) void act(() => request('/api/studio/unpair', token, { method: 'POST' }))
        }}>{state.phone_connected ? '断开并重新配对' : '重置配对码'}</button>
      </div>
      <form className="settings-form" onSubmit={event => {
        event.preventDefault()
        const publicUrl = new FormData(event.currentTarget).get('public_url')
        void act(async () => applyState(await request<Snapshot>('/api/studio/connection', token, { method: 'POST', body: { public_url: publicUrl } })))
      }}><label htmlFor="public-url">HTTPS 入口</label><input id="public-url" name="public_url" type="url" defaultValue={state.public_url ?? ''} key={state.public_url} required placeholder="https://palm.example.com" />
        <button className="button" disabled={pending}>更新入口</button></form>
    </div>
  } else if (state && panel?.kind === 'diagnostics') {
    panelBody = <Diagnostics state={state} result={state.latest} />
  } else if (state && panel?.kind === 'new') {
    panelBody = <form className="person-form" onSubmit={createPerson}>
      <div><label htmlFor="person-name">姓名或昵称</label><input id="person-name" name="name" maxLength={40} required autoComplete="off" placeholder="输入姓名或昵称" /></div>
      <div><label htmlFor="avatar">上传头像 <small>可选</small></label><input id="avatar" name="avatar" type="file" accept="image/jpeg,image/png,image/webp" />
        <p className="muted">默认使用姓名首字作为头像。</p></div>
      <fieldset><legend>选择手别</legend><div className="side-options">{sides.map(side => <label key={side}><input type="radio" name="side" value={side} required />{handName(side)}</label>)}</div></fieldset>
      <button className="button primary" disabled={blocked}>开始手机录入</button>
    </form>
  } else if (panel?.kind === 'person') {
    panelBody = person ? <div className="person-detail">
      <div className="profile-heading"><Avatar id={person.id} name={person.name} hasAvatar={person.has_avatar} token={token} color={colors.get(person.id)} large />
        <div><h3>{person.name}</h3><p className="muted">已录入 {person.sides.length} 只手</p></div></div>
      {Boolean(person.outdated_sides?.length) && <p className="muted">旧模型的掌纹需重录。三张照片全部通过后才会替换旧模板。</p>}
      {Boolean(person.fused_sides?.length) && <p className="muted">标有「仅均值」的手仍可识别，重录后可逐张比对。</p>}
      {sides.map(side => {
        const outdated = person.outdated_sides?.includes(side)
        const recorded = person.sides.includes(side) || outdated
        return <div className="hand-action" key={side}><span>{handName(side)} <small>{outdated ? '需重录' : person.fused_sides?.includes(side) ? '仅均值' : recorded ? '已录入' : '待录入'}</small></span>
          <button className="button" disabled={blocked} onClick={() => enroll(side, person)}>{recorded ? '重录' : '录入'}</button>
          {recorded && <button className="button danger" disabled={blocked} onClick={() => {
            if (confirm(`删除 ${person.name} 的${handName(side)}模板？`)) void act(() => request(`/api/people/${person.id}/hands/${side}`, token, { method: 'DELETE' }))
          }}>删除</button>}</div>
      })}
      <button className="button quiet danger" disabled={blocked} onClick={() => {
        if (confirm(`删除 ${person.name} 的档案和全部掌纹？`)) void act(() => request(`/api/people/${person.id}`, token, { method: 'DELETE' }), true)
      }}>删除人物</button>
    </div> : <p className="muted">该人物档案已移除。</p>
  }

  return <>
    <header className="topbar"><div className="topbar-inner">
      <div className="brand"><img className="brand-icon" src="/assets/brand/palm-192.png" alt="" width="36" height="36" /><strong>PalmVerify</strong><h1>掌纹工作台</h1></div>
      <div className="header-actions">
        <span className="service"><span className={`status-dot ${connected ? 'online' : 'pending'}`} />{connected ? '本地服务在线' : '正在连接'}</span>
        <ThemeToggle />
        <button className="button" disabled={!state} onClick={() => openPanel({ kind: 'device' })}><Smartphone />设备连接</button>
        <button className="button" aria-pressed={demo} onClick={() => setDemo(!demo)}>{demo ? <Minimize2 /> : <Maximize2 />}{demo ? '退出演示' : '演示视图'}</button>
      </div>
    </div></header>
    <main className={`workspace${demo ? ' demo-view' : ''}`}>
      {connection && <div className="notice" role="status">{connection}<button className="button quiet" onClick={() => location.reload()}>刷新</button></div>}
      {!panelOpen && problem && <p className="notice error" role="alert">{problem}</p>}
      <div className="work-grid">
        <div className="workflow-surface surface">
          <section className={`result-surface${enrolling ? ' enrolling' : ''}`} aria-labelledby="result-title">
            {!enrolling && <img className="palm-visual" src="/assets/brand/palm-scan.webp" alt="" />}
            <div className="surface-heading"><h2 id="result-title"><ScanLine />{enrolling ? '掌纹录入' : '刷掌识别'}</h2>
              <button className="channel" disabled={!state} onClick={() => openPanel({ kind: 'device' })}>
                <span className={`status-dot ${connected && (state?.phone_connected || tunnel === 'connected') ? 'online' : 'pending'}`} />{channelText}<ChevronRight />
              </button>
            </div>
            <div className="result-content" aria-live="polite">
              {state && token ? enrolling ? <Enrollment state={state} disabled={blocked} diagnostics={state.phone_connected ? diagnostics :
                <button className="button quiet" onClick={() => openPanel({ kind: 'device' })}>连接采集端</button>}
                onRetake={id => void act(() => request(`/api/studio/samples/${id}`, token, { method: 'DELETE' }))} onCancel={cancelEnrollment} /> : showPair ?
                <div className="pair-inline">
                  {pairing && state.phone_url ? <>
                    <h3>扫码连接手机</h3>
                    <PairCode url={state.phone_url} token={token} />
                    <p>配对后手机可管理人员，请仅用可信设备扫码</p>
                  </> : <div className="waiting">
                    <h3>{issue ? '手机通道已断开' : tunnel === 'starting' ? '正在连接通道' : '连接采集端'}</h3>
                    <p>{issue ? '检查网络和代理设置，通道恢复后再扫码。' : tunnel === 'starting' ? '连接成功后会显示配对码。' : '设置手机入口，或使用电脑摄像头。'}</p>
                    <button className="button" onClick={() => openPanel({ kind: 'device' })}><Settings2 />连接设置</button>
                  </div>}
                </div> : <ResultSummary state={state} token={token} colors={colors} diagnostics={diagnostics} /> :
                <p>正在连接本地服务…</p>}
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
          </Dialog.Title><Dialog.Close className="button icon-button" aria-label="关闭"><X /></Dialog.Close></div>
          <div className="drawer-body">{panelBody}{problem && <p className="notice error" role="alert">{problem}</p>}{notice && <p className="notice" role="status">{notice}</p>}</div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  </>
}

createRoot(document.getElementById('root')!).render(<App />)
