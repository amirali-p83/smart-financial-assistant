/**
 * Registration page (phase 4). RHF + zod mirrors the server password policy:
 * 10..128 chars, not all digits, must not contain a ≥4-char slice of the email.
 * Server WEAK_PASSWORD / EMAIL_ALREADY_REGISTERED map onto the right fields.
 * Uses useAuth().register so the AuthProvider state updates before navigation.
 */

import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link, useNavigate } from 'react-router-dom'
import { z } from 'zod'
import { useAuth } from '@/auth/useAuth'
import { mapApiErrorToFields } from '@/auth/errorMap'
import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { TextField } from '@/components/ui/TextField'

/** Same policy as backend/services/auth.py: 10..128, not digits-only, no email slice. */
function passwordChecks(pw: string, email: string): string | null {
  if (pw.length < 10 || pw.length > 128) return 'رمز عبور باید بین ۱۰ تا ۱۲۸ نویسه باشد.'
  if (/^\d+$/.test(pw)) return 'رمز عبور نمی‌تواند فقط عدد باشد.'
  const local = email.split('@')[0] ?? ''
  for (let i = 0; i + 4 <= local.length; i += 1) {
    if (pw.includes(local.slice(i, i + 4))) {
      return 'رمز عبور نباید بخشی از ایمیل شما را شامل شود.'
    }
  }
  return null
}

const schema = z
  .object({
    business_name: z.string().trim().min(1, 'نام کسب‌وکار را وارد کنید.').max(120),
    full_name: z.string().trim().min(1, 'نام و نام‌خانوادگی را وارد کنید.').max(120),
    email: z.string().min(1, 'ایمیل را وارد کنید.').email('قالب ایمیل درست نیست.'),
    password: z.string().min(1, 'رمز عبور را وارد کنید.'),
  })
  .superRefine((values, ctx) => {
    const problem = passwordChecks(values.password, values.email)
    if (problem) ctx.addIssue({ code: 'custom', path: ['password'], message: problem })
  })
type RegisterValues = z.infer<typeof schema>

export function RegisterPage() {
  const navigate = useNavigate()
  const { register } = useAuth()
  const form = useForm<RegisterValues>({
    resolver: zodResolver(schema),
    defaultValues: { business_name: '', full_name: '', email: '', password: '' },
  })

  const mutation = useMutation({
    mutationFn: (values: RegisterValues) =>
      register({
        business_name: values.business_name.trim(),
        full_name: values.full_name.trim(),
        email: values.email,
        password: values.password,
      }),
    onSuccess: () => navigate('/', { replace: true }),
    onError: (error) => {
      const { fields, formError } = mapApiErrorToFields(error, 'password')
      for (const [field, err] of Object.entries(fields)) {
        form.setError(field as keyof RegisterValues, { message: err.message })
      }
      if (formError) form.setError('root', { message: formError })
    },
  })

  return (
    <div className="flex min-h-dvh items-center justify-center bg-surface-bg px-4 py-8">
      <div className="w-full max-w-md">
        <div className="mb-6 flex flex-col items-center gap-3">
          <Logo />
          <h1 className="text-xl font-extrabold">ساخت حساب جدید</h1>
          <p className="text-sm text-ink-500">
            چند ثانیه طول می‌کشد؛ بعد از ثبت، دسته‌های پیش‌فرض آماده‌ی شما هستند.
          </p>
        </div>
        <form
          className="space-y-4 rounded-card bg-white p-6 shadow-card"
          onSubmit={form.handleSubmit((values) => mutation.mutate(values))}
          noValidate
        >
          {form.formState.errors.root && (
            <p
              role="alert"
              className="rounded-control bg-expense-50 px-3 py-2 text-sm text-expense-500"
            >
              {form.formState.errors.root.message}
            </p>
          )}
          <Field
            label="نام کسب‌وکار"
            error={form.formState.errors.business_name?.message}
            htmlFor="reg-business"
          >
            <TextField id="reg-business" {...form.register('business_name')} />
          </Field>
          <Field
            label="نام و نام‌خانوادگی"
            error={form.formState.errors.full_name?.message}
            htmlFor="reg-name"
          >
            <TextField id="reg-name" autoComplete="name" {...form.register('full_name')} />
          </Field>
          <Field label="ایمیل" error={form.formState.errors.email?.message} htmlFor="reg-email">
            <TextField
              id="reg-email"
              type="email"
              dir="ltr"
              autoComplete="email"
              placeholder="name@example.com"
              {...form.register('email')}
            />
          </Field>
          <Field
            label="رمز عبور"
            hint="حداقل ۱۰ نویسه؛ ترکیبی از حرف و عدد."
            error={form.formState.errors.password?.message}
            htmlFor="reg-password"
          >
            <TextField
              id="reg-password"
              type="password"
              autoComplete="new-password"
              {...form.register('password')}
            />
          </Field>
          <Button type="submit" disabled={mutation.isPending} className="w-full">
            {mutation.isPending ? 'در حال ساخت حساب…' : 'ساخت حساب'}
          </Button>
        </form>
        <p className="mt-4 text-center text-sm text-ink-500">
          حساب دارید؟{' '}
          <Link to="/login" className="font-bold text-primary-600 hover:underline">
            وارد شوید
          </Link>
        </p>
      </div>
    </div>
  )
}
