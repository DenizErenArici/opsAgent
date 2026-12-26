import { Printer } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Button } from '../ui'

// Tarayıcının yazdırması: "PDF olarak kaydet" ile PDF. Ek paket yok; düzen index.css @media print.
export function PrintButton() {
  const { t } = useTranslation()
  return (
    <Button variant="ghost" className="no-print" onClick={() => window.print()}>
      <Printer className="size-4" strokeWidth={1.5} />{t('evals.print')}
    </Button>
  )
}
