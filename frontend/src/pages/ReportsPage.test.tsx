/**
 * ReportsPage tests (phase 6 «گزارش‌ها»): the five report tabs over a stubbed
 * fetch — monthly summary with month navigation, cash-flow and profit-loss
 * range reports, and upcoming obligations with the no-double-count totals.
 */

import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ReportsPage } from './ReportsPage'
import { renderApp } from '@/test/render'

const SERIES = [
  {
    jalali_year: 1405,
    jalali_month: 8,
    start: '2026-10-23',
    end: '2026-11-21',
    income_rial: 100_000_000,
    expense_rial: 40_000_000,
  },
  {
    jalali_year: 1405,
    jalali_month: 9,
    start: '2026-11-22',
    end: '2026-12-21',
    income_rial: 60_000_000,
    expense_rial: 50_000_000,
  },
]

const MONTHLY = {
  jalali_year: 1405,
  jalali_month: 8,
  start: '2026-10-23',
  end: '2026-11-21',
  income_rial: 100_000_000,
  expense_rial: 40_000_000,
  profit_rial: 60_000_000,
  net_cash_flow_rial: 55_000_000,
  income_change_percent: 25,
  expense_change_percent: -10,
}

const CASH_FLOW = {
  start: '2026-10-23',
  end: '2026-11-21',
  inflow_rial: 120_000_000,
  outflow_rial: 65_000_000,
  net_rial: 55_000_000,
}

const PROFIT_LOSS = {
  start: '2026-10-23',
  end: '2026-11-21',
  income_rial: 100_000_000,
  expense_rial: 40_000_000,
  profit_rial: 60_000_000,
  income_by_category: [
    { category_id: 'c1', category_name: 'فروش', amount_rial: 60_000_000 },
    { category_id: 'c2', category_name: 'خدمات', amount_rial: 40_000_000 },
  ],
  expense_by_category: [{ category_id: 'c3', category_name: 'اجاره', amount_rial: 40_000_000 }],
}

const PARTIES = [
  { id: 'p1', name: 'تأمین‌کنندهٔ آزمون', type: 'business' },
  { id: 'p2', name: 'مشتری آزمون', type: 'individual' },
]

const OBLIGATIONS = {
  direction: 'payable',
  until: '2026-12-21',
  total_rial: 25_000_000,
  undated_total_rial: 5_000_000,
  items: [
    {
      source: 'cheque',
      id: 'ch1',
      party_id: 'p1',
      due_date: '2026-12-10',
      amount_rial: 20_000_000,
    },
    {
      source: 'debt',
      id: 'd1',
      party_id: 'p2',
      due_date: null,
      amount_rial: 5_000_000,
    },
  ],
}

const RECEIVABLES = {
  direction: 'receivable',
  until: '2026-12-21',
  total_rial: 0,
  undated_total_rial: 0,
  items: [],
}

interface StubOptions {
  series?: unknown[]
  monthly?: unknown
  cashFlow?: unknown
  profitLoss?: unknown
  obligations?: unknown
  receivables?: unknown
  parties?: unknown[]
}

function stubReportsApi(opts: StubOptions = {}) {
  const {
    series = SERIES,
    monthly = MONTHLY,
    cashFlow = CASH_FLOW,
    profitLoss = PROFIT_LOSS,
    obligations = OBLIGATIONS,
    receivables = RECEIVABLES,
    parties = PARTIES,
  } = opts
  const calls: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const url = String(input)
      calls.push(url)
      const body = (data: unknown) =>
        Promise.resolve(new Response(JSON.stringify({ data, meta: {} }), { status: 200 }))
      if (url.includes('/reports/income-expense-series')) return body(series)
      if (url.includes('/reports/monthly')) return body(monthly)
      if (url.includes('/reports/cash-flow')) return body(cashFlow)
      if (url.includes('/reports/profit-loss')) return body(profitLoss)
      if (url.includes('/reports/obligations')) {
        return body(url.includes('direction=receivable') ? receivables : obligations)
      }
      if (url.includes('/parties')) return body(parties)
      return body({ status: 'ok' })
    }),
  )
  return calls
}

afterEach(() => vi.unstubAllGlobals())

function clickTab(name: string) {
  return userEvent.setup().click(screen.getByRole('radio', { name }))
}

describe('ReportsPage', () => {
  it('shows the five report tabs and renders the income/expense chart by default', async () => {
    stubReportsApi()

    renderApp(<ReportsPage />, '/reports')

    for (const label of ['درآمد و هزینه', 'ماهانه', 'جریان نقدی', 'سود و زیان', 'تعهدات آینده']) {
      expect(screen.getByRole('radio', { name: label })).toBeInTheDocument()
    }
    // the month rows of the default 12-month series request (labels are ۱۴۰۵/۰۸)
    expect(await screen.findByText('۱۴۰۵/۰۸')).toBeInTheDocument()
    expect(screen.getByText('۱۴۰۵/۰۹')).toBeInTheDocument()
  })

  it('monthly tab: renders summary rows and navigates to the previous month', async () => {
    const calls = stubReportsApi()

    renderApp(<ReportsPage />, '/reports')

    await clickTab('ماهانه')

    expect(await screen.findByText('درآمد')).toBeInTheDocument()
    expect(screen.getByText('سود / زیان')).toBeInTheDocument()
    expect(screen.getByText('جریان نقدی خالص')).toBeInTheDocument()
    // ChangeBadge renders the income_change_percent as Persian digits with ٪
    expect(screen.getByText((_, el) => el?.textContent === '+۲۵٪' && el.tagName === 'BDI')).toBeInTheDocument()
    expect(screen.getByText((_, el) => el?.textContent === '−۱۰٪' && el.tagName === 'BDI')).toBeInTheDocument()

    // month navigation fetches the previous Jalali month (whatever "today" is)
    const monthlyCalls = () => calls.filter((u) => u.includes('/reports/monthly'))
    const initial = monthlyCalls()[0]
    expect(initial).toBeDefined()

    await userEvent.setup().click(screen.getByRole('button', { name: 'ماه قبل' }))

    await waitFor(() => {
      expect(monthlyCalls().some((u) => u !== initial)).toBe(true)
    })
  })

  it('cash-flow tab: shows inflow/outflow/net for the default range', async () => {
    stubReportsApi()

    renderApp(<ReportsPage />, '/reports')

    await clickTab('جریان نقدی')

    expect(await screen.findByText('ورودی نقدی')).toBeInTheDocument()
    expect(screen.getByText('خروجی نقدی')).toBeInTheDocument()
    expect(screen.getByText('خالص')).toBeInTheDocument()
  })

  it('profit-loss tab: shows totals and the category breakdown tables', async () => {
    stubReportsApi()

    renderApp(<ReportsPage />, '/reports')

    await clickTab('سود و زیان')

    // the section heading (the tab itself has the same label)
    expect(await screen.findByText('درآمد به تفکیک دسته')).toBeInTheDocument()
    expect(screen.getByText('هزینه به تفکیک دسته')).toBeInTheDocument()
    expect(screen.getByText('فروش')).toBeInTheDocument()
    expect(screen.getByText('اجاره')).toBeInTheDocument()
  })

  it('obligations tab: lists cheques and debts with party names and totals', async () => {
    stubReportsApi()

    renderApp(<ReportsPage />, '/reports')

    await clickTab('تعهدات آینده')

    expect(await screen.findByText('تأمین‌کنندهٔ آزمون')).toBeInTheDocument()
    expect(screen.getByText('مشتری آزمون')).toBeInTheDocument()
    expect(screen.getByText('چک')).toBeInTheDocument()
    expect(screen.getByText('بدهی')).toBeInTheDocument()
    expect(screen.getByText('بدون تاریخ')).toBeInTheDocument()
    // undated note is shown because undated_total_rial > 0
    expect(
      screen.getByText('موارد بدون تاریخ سررسید (در جمع بالا حساب نمی‌شوند):', { exact: false }),
    ).toBeInTheDocument()
  })

  it('obligations tab: switches to receivable direction and shows the empty state', async () => {
    stubReportsApi()

    renderApp(<ReportsPage />, '/reports')

    await clickTab('تعهدات آینده')
    await userEvent.setup().click(screen.getByRole('radio', { name: 'درآمد انتظاری (مطالبات)' }))

    expect(await screen.findByText('موردی نیست')).toBeInTheDocument()
  })
})
