import type { components, paths } from './schema'

/**
 * Compile-time checks on the generated contract (they are verified by `pnpm typecheck`).
 * If the backend changes a field these stop compiling, long before a user sees a bug.
 */
describe('generated API types', () => {
  it('describe the endpoints the frontend will call', () => {
    const endpoints: (keyof paths)[] = [
      '/api/v1/auth/login',
      '/api/v1/auth/refresh',
      '/api/v1/dashboard',
      '/api/v1/cheques/{cheque_id}/clear',
      '/api/v1/debts/{debt_id}/settlements',
      '/api/v1/transfers',
    ]
    expect(endpoints).toHaveLength(6)
  })

  it('model money as integers and dates as ISO strings', () => {
    expectTypeOf<components['schemas']['TransactionView']['amount_rial']>().toEqualTypeOf<number>()
    expectTypeOf<components['schemas']['DebtView']['remaining_rial']>().toEqualTypeOf<number>()
    expectTypeOf<
      components['schemas']['CreateTransaction']['occurred_on']
    >().toEqualTypeOf<string>()
    expectTypeOf<components['schemas']['DashboardView']['income_change_percent']>().toEqualTypeOf<
      number | null
    >()
  })

  it('restrict enums to the values the backend accepts', () => {
    expectTypeOf<components['schemas']['ChequeView']['status']>().toEqualTypeOf<
      'pending' | 'cleared' | 'bounced' | 'cancelled'
    >()
    expectTypeOf<components['schemas']['DebtView']['direction']>().toEqualTypeOf<
      'payable' | 'receivable'
    >()
  })
})
