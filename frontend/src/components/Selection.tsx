import { useMutation } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { Button, Spinner } from '../ui'

type Id = string | number
export interface Selection { ids: Id[]; picked: Id[]; toggle: (id: Id) => void; toggleAll: () => void; clear: () => void }

/** Listede çoklu seçim. ids: ekranda seçilebilen satırlar; sayfa ya da süzgeç değişince görünmeyen seçim sayılmaz. */
export function useSelection(ids: Id[]): Selection {
  const [set, setSet] = useState<ReadonlySet<Id>>(new Set())
  const picked = ids.filter((id) => set.has(id))
  return {
    ids, picked,
    toggle: (id) => setSet((old) => { const next = new Set(old); if (!next.delete(id)) next.add(id); return next }),
    toggleAll: () => setSet(new Set(picked.length === ids.length ? [] : ids)),
    clear: () => setSet(new Set()),
  }
}

export function SelectAll({ sel }: { sel: Selection }) {
  const { t } = useTranslation()
  const all = sel.ids.length > 0 && sel.picked.length === sel.ids.length
  return <input type="checkbox" aria-label={t('bulk.all')} title={t('bulk.all')} checked={all} disabled={sel.ids.length === 0}
    ref={(el) => { if (el) el.indeterminate = !all && sel.picked.length > 0 }} onChange={sel.toggleAll} />
}

export function SelectRow({ sel, id, label }: { sel: Selection; id: Id; label: string }) {
  const { t } = useTranslation()
  return <input type="checkbox" aria-label={t('bulk.pick', { name: label })} checked={sel.picked.includes(id)} onChange={() => sel.toggle(id)} />
}

/** Seçilen her kayıt için tek kayıtlık uç sırayla çağrılır: yetki, kural ve denetim kaydı tekli işlemle aynı.
 *  Biri olmazsa ötekiler sürer, sonuçta kaçı neden olmadı yazar.
 *  shortcut: sayfa kapanırsa kalanlar yapılmaz; yüzlerce kaydı aşan toplu işlem gerekirse sunucuda iş kuyruğuna taşınır. */
export function useBulk(sel: Selection, refresh: () => unknown) {
  const [done, setDone] = useState(0)
  const run = useMutation({
    mutationFn: async ({ ids, call }: { ids: Id[]; call: (id: Id) => Promise<unknown> }) => {
      const errors: string[] = []
      setDone(0)
      for (const id of ids) {
        try { await call(id) } catch (e) { errors.push(e instanceof Error ? e.message : String(e)) }
        setDone((n) => n + 1)
      }
      return { ok: ids.length - errors.length, errors }
    },
    onSettled: () => { sel.clear(); void refresh() },
  })
  return { start: (call: (id: Id) => Promise<unknown>) => run.mutate({ ids: sel.picked, call }), busy: run.isPending, total: run.variables?.ids.length ?? 0, done, result: run.data, dismiss: run.reset }
}

/** Seçim varken tablonun üstünde: kaç kayıt seçili + yapılabilecekler; işlem bitince sonucu. */
export function BulkBar({ sel, bulk, children }: { sel: Selection; bulk: ReturnType<typeof useBulk>; children: ReactNode }) {
  const { t } = useTranslation()
  if (!bulk.busy && !bulk.result && sel.picked.length === 0) return null
  return (
    <div role="status" className="flex min-h-14 flex-wrap items-center gap-2 border-b border-line bg-accent-soft px-4 py-2.5 text-[13px] text-ink">
      {bulk.busy ? <Spinner label={t('bulk.running', { done: bulk.done, total: bulk.total })} />
        : sel.picked.length > 0 ? (
          <>
            <span className="mr-2 font-medium">{t('bulk.count', { n: sel.picked.length })}</span>
            {children}
            <Button size="sm" variant="ghost" onClick={sel.clear}>{t('bulk.clear')}</Button>
          </>
        ) : bulk.result && (
          <>
            <span>{t('bulk.ok', { n: bulk.result.ok })}</span>
            {bulk.result.errors.length > 0 && <span className="text-bad">{t('bulk.failed', { n: bulk.result.errors.length, why: [...new Set(bulk.result.errors)].slice(0, 2).join(' ') })}</span>}
            <Button size="sm" variant="ghost" onClick={bulk.dismiss}>{t('common.close')}</Button>
          </>
        )}
    </div>
  )
}
