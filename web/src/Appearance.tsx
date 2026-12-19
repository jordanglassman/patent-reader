import { useLayoutEffect, useState } from 'react'
import { Check, Monitor, Palette, X } from 'lucide-react'
import { privateMode } from './private'

const themes = {
  system: 'System',
  classic: 'Classic',
  paper: 'Paper',
  gray: 'Soft Gray',
  dark: 'Dark',
  midnight: 'Midnight',
  contrast: 'High Contrast',
}
const treatments = {
  original: 'Original',
  warm: 'Warm paper',
  dim: 'Dimmed',
  inverted: 'Inverted',
}

function usePreference<T extends string>(key: string, options: Record<T, string>, fallback: NoInfer<T>) {
  const [value, setValue] = useState<T>(() => {
    try {
      const saved = localStorage.getItem('cited.' + key)
      if (saved && Object.hasOwn(options, saved)) return saved as T
    } catch {
      // Storage can be disabled by browser settings.
    }
    return fallback
  })
  const [unsaved, setUnsaved] = useState(false)
  useLayoutEffect(() => {
    const root = document.documentElement
    if (value === 'system') {
      const media = matchMedia('(prefers-color-scheme: dark)')
      const apply = () => {
        root.dataset.theme = media.matches ? 'dark' : 'classic'
      }
      apply()
      media.addEventListener('change', apply)
      return () => media.removeEventListener('change', apply)
    }
    root.dataset[key] = value
  }, [key, value])
  function change(next: T) {
    setValue(next)
    if (privateMode) return
    try {
      localStorage.setItem('cited.' + key, next)
      setUnsaved(false)
    } catch {
      setUnsaved(true)
    }
  }
  return { value, change, unsaved }
}

export function Appearance() {
  const theme = usePreference('theme', themes, 'classic')
  const pdf = usePreference('pdf', treatments, 'original')
  const drawings = usePreference('drawings', treatments, 'original')
  return (
    <>
      <button
        className="appearanceTrigger"
        title="Change the theme, PDF and drawing colors"
        aria-label="Appearance"
        popoverTarget="appearance"
      >
        <Palette />
      </button>
      <div id="appearance" popover="auto" role="dialog" aria-label="Appearance">
        <div className="appearanceTitle">
          <strong>Appearance</strong>
          <button
            title="Close appearance settings"
            aria-label="Close appearance"
            popoverTarget="appearance"
            popoverTargetAction="hide"
          >
            <X />
          </button>
        </div>
        <div className="themeGrid" role="group" aria-label="Reader theme">
          {(Object.keys(themes) as (keyof typeof themes)[]).map((id) => (
            <button
              title={id === 'system' ? 'Follow your device’s light or dark setting' : 'Use the ' + themes[id] + ' theme'}
              key={id} aria-pressed={id === theme.value} onClick={() => theme.change(id)}>
              {id === 'system' ? (
                <Monitor />
              ) : (
                <span aria-hidden="true" data-theme={id}>
                  Aa
                </span>
              )}
              {themes[id]}
              {id === theme.value && <Check />}
            </button>
          ))}
        </div>
        <div className="treatments">
          {(
            [
              ['PDF', pdf],
              ['Drawings', drawings],
            ] as const
          ).map(([name, setting]) => (
            <label key={name}>
              {name}
              <select
                title={'Change colors for ' + name + ' only'}
                aria-label={name + ' appearance'}
                value={setting.value}
                onChange={(e) => setting.change(e.target.value as keyof typeof treatments)}
              >
                {Object.entries(treatments).map(([id, title]) => (
                  <option key={id} value={id}>
                    {title}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
        <p>Display only. Use Original to verify photographs and shading.</p>
        {privateMode && <p>Changes apply only to this private tab.</p>}
        {(theme.unsaved || pdf.unsaved || drawings.unsaved) && (
          <p role="alert">This browser could not save your preferences.</p>
        )}
      </div>
    </>
  )
}
