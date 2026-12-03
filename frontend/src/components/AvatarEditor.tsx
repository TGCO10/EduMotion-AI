import { AvatarConfig } from '../types'

export const DEFAULT_AVATAR: AvatarConfig = {
  style: 'teacher',
  skin_tone: '#F2C9A0',
  hair_color: '#33251C',
  shirt_color: '#2F6FED',
  accent_color: '#FF6B35',
  background_theme: 'classroom',
  motion: 'normal',
  presenter_mode: 'auto',
  art_style: 'ghibli',
  character_asset_id: '',
  remove_background: true,
  mirror_character: false,
  mouth_x: 0.5,
  mouth_y: 0.42,
  mouth_width: 0.22,
  mouth_height: 0.09,
}

const STYLES = [
  { value: 'teacher', label: 'Teacher' },
  { value: 'scientist', label: 'Scientist (glasses)' },
  { value: 'mentor', label: 'Mentor (silver hair)' },
  { value: 'student', label: 'Student' },
]

const THEMES = [
  { value: 'classroom', label: 'Classroom' },
  { value: 'ocean', label: 'Ocean' },
  { value: 'sunset', label: 'Sunset' },
  { value: 'neutral', label: 'Neutral' },
]

const MOTIONS = [
  { value: 'calm', label: 'Calm' },
  { value: 'normal', label: 'Natural' },
  { value: 'energetic', label: 'Energetic' },
]

const ART_STYLES = [
  { value: 'ghibli', label: 'Ghibli / watercolour' },
  { value: 'pixel', label: 'Pixel art' },
  { value: 'anime', label: 'Modern anime' },
  { value: 'none', label: 'Faithful stylised' },
]

const MODES = [
  { value: 'auto', label: 'Image if uploaded, else drawn' },
  { value: 'image', label: 'Uploaded character image' },
  { value: 'drawn', label: 'Drawn presenter' },
]

function SelectField({
  label, value, options, onChange,
}: {
  label: string
  value: string
  options: { value: string; label: string }[]
  onChange: (value: string) => void
}) {
  return (
    <div>
      <label className="label">{label}</label>
      <select className="input" value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>{option.label}</option>
        ))}
      </select>
    </div>
  )
}

function ColorField({
  label, value, onChange,
}: {
  label: string
  value: string
  onChange: (value: string) => void
}) {
  return (
    <div>
      <label className="label">{label}</label>
      <div style={{ display: 'flex', alignItems: 'center', gap: '8px', border: '3px solid #000', background: '#fff', padding: '4px' }}>
        <input
          type="color"
          value={value}
          onChange={(e) => onChange(e.target.value.toUpperCase())}
          style={{ width: '46px', height: '36px', border: 'none', background: 'none', cursor: 'pointer', padding: 0 }}
        />
        <span style={{ fontFamily: '"Space Mono"', fontSize: '13px' }}>{value.toUpperCase()}</span>
      </div>
    </div>
  )
}

function ToggleField({
  label, value, onChange,
}: {
  label: string
  value: boolean
  onChange: (value: boolean) => void
}) {
  return (
    <label style={{ display: 'flex', alignItems: 'center', gap: '10px', cursor: 'pointer', fontFamily: '"Work Sans"', fontSize: '13px' }}>
      <input type="checkbox" checked={value} onChange={(e) => onChange(e.target.checked)} style={{ width: '18px', height: '18px' }} />
      {label}
    </label>
  )
}

function RangeField({
  label, value, min, max, step, onChange,
}: {
  label: string
  value: number
  min: number
  max: number
  step: number
  onChange: (value: number) => void
}) {
  return (
    <div>
      <label className="label">{label} · {value.toFixed(2)}</label>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        style={{ width: '100%' }}
      />
    </div>
  )
}

export default function AvatarEditor({
  value, onChange,
}: {
  value: AvatarConfig
  onChange: (value: AvatarConfig) => void
}) {
  const config: AvatarConfig = { ...DEFAULT_AVATAR, ...value }
  const patch = (part: Partial<AvatarConfig>) => onChange({ ...config, ...part })
  const usesImage = config.presenter_mode === 'image' || (config.presenter_mode === 'auto')

  return (
    <div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '18px' }}>
        <SelectField label="PRESENTER SOURCE" value={config.presenter_mode ?? 'auto'} options={MODES} onChange={(v) => patch({ presenter_mode: v as AvatarConfig['presenter_mode'] })} />
        <SelectField label="ART DIRECTION" value={config.art_style ?? 'ghibli'} options={ART_STYLES} onChange={(v) => patch({ art_style: v as AvatarConfig['art_style'] })} />
        <SelectField label="BACKGROUND" value={config.background_theme} options={THEMES} onChange={(v) => patch({ background_theme: v as AvatarConfig['background_theme'] })} />
        <SelectField label="MOVEMENT" value={config.motion} options={MOTIONS} onChange={(v) => patch({ motion: v as AvatarConfig['motion'] })} />
        <ColorField label="ACCENT COLOUR" value={config.accent_color} onChange={(v) => patch({ accent_color: v })} />
      </div>

      {usesImage && (
        <div style={{ marginTop: '20px', paddingTop: '18px', borderTop: '2px solid #ddd' }}>
          <div className="label" style={{ marginBottom: '10px' }}>IMAGE LIP-SYNC CALIBRATION</div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '14px' }}>
            <RangeField label="MOUTH X" value={config.mouth_x ?? 0.5} min={0.05} max={0.95} step={0.01} onChange={(v) => patch({ mouth_x: v })} />
            <RangeField label="MOUTH Y" value={config.mouth_y ?? 0.42} min={0.05} max={0.95} step={0.01} onChange={(v) => patch({ mouth_y: v })} />
            <RangeField label="MOUTH WIDTH" value={config.mouth_width ?? 0.22} min={0.05} max={0.6} step={0.01} onChange={(v) => patch({ mouth_width: v })} />
            <RangeField label="MOUTH HEIGHT" value={config.mouth_height ?? 0.09} min={0.02} max={0.3} step={0.01} onChange={(v) => patch({ mouth_height: v })} />
          </div>
          <div style={{ display: 'flex', gap: '24px', marginTop: '16px', flexWrap: 'wrap' }}>
            <ToggleField label="Remove simple backgrounds" value={config.remove_background ?? true} onChange={(v) => patch({ remove_background: v })} />
            <ToggleField label="Mirror character image" value={config.mirror_character ?? false} onChange={(v) => patch({ mirror_character: v })} />
          </div>
          <p style={{ fontFamily: '"Work Sans"', fontSize: '12px', color: '#555', marginTop: '12px', lineHeight: '1.5' }}>
            Mouth values are fractions of the visible character. Adjust them after a test render if the
            mouth overlay sits too high, low, wide or narrow.
          </p>
        </div>
      )}

      {config.presenter_mode === 'drawn' && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(190px, 1fr))', gap: '18px', marginTop: '20px' }}>
          <SelectField label="AVATAR STYLE" value={config.style} options={STYLES} onChange={(v) => patch({ style: v as AvatarConfig['style'] })} />
          <ColorField label="SKIN TONE" value={config.skin_tone} onChange={(v) => patch({ skin_tone: v })} />
          <ColorField label="HAIR COLOUR" value={config.hair_color} onChange={(v) => patch({ hair_color: v })} />
          <ColorField label="SHIRT COLOUR" value={config.shirt_color} onChange={(v) => patch({ shirt_color: v })} />
        </div>
      )}
    </div>
  )
}
