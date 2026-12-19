/**
 * Login page (phase 4). RHF + zod; server field errors land under the inputs.
 * EMAIL_ALREADY_REGISTERED-style form errors show above the submit button.
 * Uses useAuth().login so the AuthProvider state updates before navigation
 * (RequireAuth would otherwise bounce us back to /login).
 */

import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { useForm } from 'react-hook-form'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { z } from 'zod'
import { useAuth } from '@/auth/useAuth'
import { mapApiErrorToFields } from '@/auth/errorMap'
import { Logo } from '@/components/Logo'
import { Button } from '@/components/ui/Button'
import { Field } from '@/components/ui/Field'
import { TextField } from '@/components/ui/TextField'

const schema = z.object({
  email: z.string().min(1, 'ایمیل را وارد کنید.').email('قالب ایمیل درست نیست.'),
  password: z.string().min(1, 'رمز عبور را وارد کنید.'),
})
type LoginValues = z.infer<typeof schema>

export function LoginPage() {
  const navigate = useNavigate()
  const location = useLocation() as { state?: { from?: string } }
  const { login } = useAuth()
  const form = useForm<LoginValues>({
    resolver: zodResolver(schema),
    defaultValues: { email: '', password: '' },
  })

  const mutation = useMutation({
    mutationFn: (values: LoginValues) => login(values.email, values.password),
    onSuccess: () => {
      const from = location.state?.from
      navigate(from && from !== '/login' ? from : '/', { replace: true })
    },
    onError: (error) => {
      const { fields, formError } = mapApiErrorToFields(error, 'password')
      for (const [field, err] of Object.entries(fields)) {
        form.setError(field as keyof LoginValues, { message: err.message })
      }
      if (formError) form.setError('root', { message: formError })
    },
  })

  return (
    <div className="flex min-h-dvh items-center justify-center bg-surface-bg px-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex flex-col items-center gap-3">
          <Logo />
          <h1 className="text-xl font-extrabold">ورود به دستیار مالی هوشمند</h1>
          <p className="text-sm text-ink-500">حساب‌های خود را از اینجا مدیریت کنید.</p>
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
          <Field label="ایمیل" error={form.formState.errors.email?.message} htmlFor="login-email">
            <TextField
              id="login-email"
              type="email"
              dir="ltr"
              autoComplete="email"
              placeholder="name@example.com"
              {...form.register('email')}
            />
          </Field>
          <Field
            label="رمز عبور"
            error={form.formState.errors.password?.message}
            htmlFor="login-password"
          >
            <TextField
              id="login-password"
              type="password"
              autoComplete="current-password"
              {...form.register('password')}
            />
          </Field>
          <Button type="submit" disabled={mutation.isPending} className="w-full">
            {mutation.isPending ? 'در حال ورود…' : 'ورود'}
          </Button>
        </form>
        <p className="mt-4 text-center text-sm text-ink-500">
          حساب ندارید؟{' '}
          <Link to="/register" className="font-bold text-primary-600 hover:underline">
            ثبت‌نام کنید
          </Link>
        </p>
      </div>
    </div>
  )
}
