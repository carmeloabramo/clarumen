import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'
import { ApiError, billingApi, type WithdrawalEligibility } from '../api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Skeleton } from '@/components/ui/skeleton'

/**
 * The withdrawal function required by art. 6:230oa BW.
 *
 * This is NOT the cancel button. Cancelling stops the next renewal and the
 * consumer keeps access to the period they paid for; withdrawing unwinds the
 * contract, ends access now and triggers a refund. Dutch law requires the second
 * to exist as its own control, and the two must not be collapsed into one.
 *
 * What the article actually prescribes, and where each part lives here:
 *
 *   (1) a clearly visible, easily accessible function, labelled legibly and
 *       unambiguously so it is evident it terminates the contract
 *          -> the section heading + `withdrawal.startCta`, which says
 *             "withdraw from the contract", not "cancel"
 *   (2) it must let the consumer give or confirm their name, the data
 *       identifying the contract, and the electronic means of confirmation
 *          -> the three fields below, prefilled but editable
 *   (3) a separate, unambiguously labelled control to confirm submission
 *          -> the two-step flow: opening the form is not submitting it, and
 *             `withdrawal.confirmCta` is a distinct second act
 *   (4) receipt confirmed without delay on a durable medium, restating the
 *       declaration's content and the date and time
 *          -> server-side, `mailer.send_withdrawal_receipt`
 *   (5) available at ALL times during the period
 *          -> eligibility is fetched live rather than read off a cached
 *             account payload, so a stale cache cannot hide it
 */
export function WithdrawalFunction() {
  const { t } = useTranslation()
  const [eligibility, setEligibility] = useState<WithdrawalEligibility | null>(null)
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [pending, setPending] = useState(false)
  const [done, setDone] = useState<string | null>(null)

  useEffect(() => {
    billingApi
      .withdrawalEligibility()
      .then((e) => {
        setEligibility(e)
        setName(e.suggested_name ?? '')
        setEmail(e.suggested_email ?? '')
      })
      .catch(() => setEligibility({ open: false }))
  }, [])

  if (eligibility === null) return <Skeleton className="h-5 w-64" />
  // Outside the period there is nothing to withdraw from. Note the server is the
  // authority — it re-checks and 409s — so hiding here is presentation, not a
  // control.
  if (!eligibility.open) return null

  const submit = async () => {
    if (pending) return
    setPending(true)
    try {
      const res = await billingApi.withdraw({
        consumer_name: name.trim(),
        confirm_email: email.trim(),
        // art. 6:230oa(3): submitting IS the confirmation step. The flag is
        // explicit so the backend can refuse anything that reached it without
        // one, rather than inferring intent from the request existing.
        confirmed: true,
      })
      setDone(res.submitted_at)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : t('withdrawal.error'))
    } finally {
      setPending(false)
    }
  }

  if (done) {
    return (
      <Alert>
        <AlertTitle>{t('withdrawal.doneTitle')}</AlertTitle>
        <AlertDescription>{t('withdrawal.doneBody')}</AlertDescription>
      </Alert>
    )
  }

  const deadline = eligibility.deadline
    ? new Date(eligibility.deadline).toLocaleDateString()
    : null

  return (
    <div className="rounded-xl border border-hairline bg-muted/30 p-5 space-y-3">
      <h3 className="text-[15px] font-medium tracking-tight text-foreground">
        {t('withdrawal.title')}
      </h3>
      <p className="text-[13px] leading-relaxed text-muted-foreground">
        {deadline
          ? t('withdrawal.introWithDeadline', { date: deadline })
          : t('withdrawal.intro')}
      </p>

      {!open ? (
        // Step one. Opening the form is deliberately not submitting it —
        // art. 6:230oa(3) wants confirmation as a separate act.
        <Button variant="outline" onClick={() => setOpen(true)}>
          {t('withdrawal.startCta')}
        </Button>
      ) : (
        <div className="space-y-3 pt-1">
          <div className="space-y-1.5">
            <Label htmlFor="wd-name">{t('withdrawal.nameLabel')}</Label>
            <Input id="wd-name" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="wd-contract">{t('withdrawal.contractLabel')}</Label>
            {/* Identifying the contract is required by (2)(b), but it is read
                only: letting the client nominate which contract it withdraws
                from would be an authorisation hole. The server resolves it. */}
            <Input
              id="wd-contract"
              readOnly
              value={
                eligibility.contract_started_at
                  ? `${eligibility.plan_tier} — ${new Date(
                      eligibility.contract_started_at,
                    ).toLocaleDateString()}`
                  : (eligibility.plan_tier ?? '')
              }
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="wd-email">{t('withdrawal.emailLabel')}</Label>
            <Input
              id="wd-email"
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </div>
          <div className="flex gap-2 pt-1">
            <Button onClick={submit} disabled={pending || !name.trim() || !email.trim()}>
              {pending ? t('withdrawal.submitting') : t('withdrawal.confirmCta')}
            </Button>
            <Button variant="ghost" onClick={() => setOpen(false)} disabled={pending}>
              {t('withdrawal.cancelCta')}
            </Button>
          </div>
        </div>
      )}
    </div>
  )
}
