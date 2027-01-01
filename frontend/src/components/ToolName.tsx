import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import { humanize, shortDesc } from '../text'
import type { ExternalTool } from '../types'
import { Mono } from '../ui'

/** Aracın çalışana okunur adı. Dış araçta (<sunucu>__<araç>) açıklamasının başı; sunucu silinmişse ham addan. */
export function toolTitle(t: TFunction, name: string, ext?: ExternalTool): string {
  const external = name.split('__', 2)[1]
  if (external === undefined) return t(`tools.${name}`, humanize(name))
  return (ext?.description && shortDesc(ext.description)) || humanize(ext?.tool ?? external)
}

/** Okunur ad + parantez içinde teknik ad. Dış aracın açıklamasını karşı sunucu yazar; gerçek ad hep görünür. */
export function ToolName({ name, ext }: { name: string; ext?: ExternalTool }) {
  const { t } = useTranslation()
  return <><span>{toolTitle(t, name, ext)}</span> <Mono>({name.split('__', 2)[1] ?? name})</Mono></>
}
