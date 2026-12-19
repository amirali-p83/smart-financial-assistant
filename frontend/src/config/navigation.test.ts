import { BOTTOM_NAV_ITEMS, NAV_ITEMS } from './navigation'

describe('navigation config (mockup)', () => {
  it('has the 9 sidebar destinations in mockup order (no dedicated parties page)', () => {
    expect(NAV_ITEMS.map((i) => i.label)).toEqual([
      'داشبورد',
      'دستیار هوشمند',
      'تراکنش‌ها',
      'حساب‌ها',
      'چک‌ها',
      'بدهی‌ها و مطالبات',
      'گزارش‌ها',
      'یادآوری‌ها',
      'تنظیمات',
    ])
  })
  it('has unique routes', () => {
    expect(new Set(NAV_ITEMS.map((i) => i.to)).size).toBe(NAV_ITEMS.length)
  })
  it('bottom bar has exactly the four mobile destinations around the central voice FAB', () => {
    expect(BOTTOM_NAV_ITEMS.map((i) => i.bottom.label)).toEqual([
      'خانه',
      'تراکنش‌ها',
      'چک‌ها',
      'گزارش‌ها',
    ])
  })
})
