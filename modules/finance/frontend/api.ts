import { form, json, query, request } from '@/api'

export type Kind = 'income' | 'bills' | 'spending' | 'savings' | 'transfer'

export interface Category {
  key: string
  label: string
  kind: Kind
}

export interface Account {
  id: string
  name: string
  kind: 'current' | 'savings' | 'credit' | 'cash' | 'investment' | 'loan'
  currency: string
  /** Pence; null when never told. */
  balance: number | null
  balance_at: string | null
  link_id: string | null
  iban_tail: string
  bank: string | null
  link_status: string | null
  valid_until: string | null
  last_synced_at: string | null
  last_error: string | null
  transactions: number
  /** Digits only; '' when not known. */
  sort_code: string
  account_number: string
  iban: string
  /** A bank's own savings pot (a Starling Space, a Monzo pot), which shares its account's details. */
  is_space: number | null
}

export interface Link {
  id: string
  /** Which bank provider reads it: a key of `BANKS` in banks.tsx, or 'enablebanking'. */
  provider: string
  aspsp: string
  country: string
  valid_until: string | null
  /** waiting: signed in, but not yet approved in the bank's app (Monzo). */
  status: 'active' | 'expired' | 'waiting'
  last_synced_at: string | null
  last_error: string | null
  /** The connection can't read sort codes and account numbers. */
  no_identifiers: boolean
}

export interface Regular {
  merchant: string
  /** Tells apart two payments to the same place, such as a bill paid twice a month. */
  id: string
  name: string
  /** Negative for money out. */
  amount: number
  every: 'week' | 'fortnight' | 'month' | 'year'
  last: string
  next: string | null
  booked?: boolean
  category: string
  kind: Kind
  incoming: boolean
  times: number
  /** What it used to cost, when the last payment changed. */
  was: number | null
}

/** A place Harbour couldn't sort, where a lot went this quarter. */
/** What a payment's category change replaced, to put back. */
export interface CategoryWas {
  merchant: string | null
  rule: string | null
  transactions: Record<string, [category: string, by: string]>
}

export interface Unsure {
  merchant: string
  name: string
  count: number
  total: number
  transaction_id: string
  suggest: string[]
}

export interface Upcoming extends Regular {
  day: string
  late: boolean
}

export interface Goal {
  id: string
  name: string
  target: number
  saved: number
  by_day: string | null
  /** What to put aside each month to reach it on time. */
  monthly: number
}

export interface Overview {
  currency: string
  today: string
  start: string
  end: string
  payday: number | null
  payday_said: boolean
  days_left: number
  income: number
  income_received: number
  income_expected: number
  income_said: boolean
  bills: number
  bills_paid: number
  set_aside: number
  spent: number
  left: number
  /** balance: worked out from the everyday account's balance (Spaces are reserved); income: from pay − bills − spending. */
  basis: 'balance' | 'income'
  in_hand: number
  in_hand_from: string[]
  reserved: number
  bills_to_come: number
  still_to_set_aside: number
  per_day: number
  categories: { category: string; spent: number; typical: number }[]
  /** Spending so far against a usual month by the same day; null without enough history. */
  pace: 'lower' | 'usual' | 'higher' | null
  usual_by_now: number
  subscriptions_monthly: number
  unsure: Unsure[]
  upcoming: Upcoming[]
  regular: Regular[]
  goals: Goal[]
  accounts: Account[]
  net_worth: number
  has_data: boolean
  links: Link[]
  bank_sync: boolean
  /** The banks that can be connected, in the order to offer them. */
  banks: BankOption[]
  category_list: Category[]
}

export interface PaymentReceipt {
  id: string
  title: string
  shop: string
  /** ISO dates, or '' when not known. */
  day: string
  return_by: string
  warranty_until: string
  /** As written, with its currency. */
  total: string
  /** The total in pence; null when there isn't one. */
  amount: number | null
  /** What was bought. */
  what: string[]
}

export interface Transaction {
  id: string
  account_id: string
  account: string
  day: string
  amount: number
  currency: string
  description: string
  payee: string
  category: string
  category_by: 'guess' | 'rule' | 'me' | 'pair'
  pending: number
  note: string
  /** Only from the list of transactions; null when none was found or chosen. */
  receipt: PaymentReceipt | null
  /** What was chosen by hand: a receipt's id, '' for none, null when it's worked out. */
  receipt_id: string | null
}

export interface BankOption {
  key: string
  name: string
  /** token: paste a token made at the bank. oauth: sign in on the bank's own page. aggregator: pick from open banking's list. */
  connect: 'token' | 'oauth' | 'aggregator'
}

/** What a sync or a first connection brought in; waiting until the bank's app approves Harbour. */
export interface Synced {
  added: number
  waiting: boolean
}

export interface Bank {
  name: string
  country: string
  logo: string | null
  max_seconds: number | null
}

declare module '@/api' {
  interface Capabilities {
    bank_sync?: boolean
  }
}

export const api = {
  overview: (today: string) => request<Overview>(`/api/finance${query({ today })}`),
  transactions: (p: { q?: string; category?: string; account?: string; before?: string; limit?: number } = {}) =>
    request<Transaction[]>(`/api/finance/transactions${query(p)}`),
  setCategory: (id: string, category: string, everywhere = true) =>
    request<{ merchant: string; moved: number; was: CategoryWas }>(`/api/finance/transactions/${id}/category`, json('PUT', { category, everywhere })),
  undoCategory: (was: CategoryWas) => request<void>('/api/finance/transactions/category/undo', json('POST', was)),
  receiptsFor: (id: string, q: string) =>
    request<(PaymentReceipt & { likely: boolean })[]>(`/api/finance/transactions/${id}/receipts${query({ q })}`),
  chooseReceipt: (id: string, receipt_id: string | null) =>
    request<void>(`/api/finance/transactions/${id}/receipt`, json('PUT', { receipt_id })),
  transaction: (id: string) => request<Transaction>(`/api/finance/transactions/${id}`),
  addAccount: (a: { name: string; kind: Account['kind']; balance: number | null }) => request<Account>('/api/finance/accounts', json('POST', a)),
  updateAccount: (id: string, changes: { name?: string; kind?: string; balance?: number; hidden?: boolean; sort_code?: string; account_number?: string }) =>
    request<Account>(`/api/finance/accounts/${id}`, json('PATCH', changes)),
  importStatement: (id: string, file: File) =>
    request<{ found: number; added: number; balance: number | null }>(`/api/finance/accounts/${id}/statement`, form({ file })),
  updatePlan: (changes: { payday?: number; income?: number; clear?: ('payday' | 'income')[] }) =>
    request<void>('/api/finance/plan', json('PATCH', changes)),
  skip: (id: string, day: string, skip = true) => request<void>('/api/finance/skip', json('PUT', { id, day, skip })),
  setRegular: (merchant: string, regular: boolean) => request<void>('/api/finance/regular', json('PUT', { merchant, regular })),
  addGoal: (g: { name: string; target: number; saved: number; by_day: string | null }) => request<{ id: string }>('/api/finance/goals', json('POST', g)),
  updateGoal: (id: string, changes: Partial<Omit<Goal, 'id' | 'monthly'>> & { archived?: boolean }) =>
    request<void>(`/api/finance/goals/${id}`, json('PATCH', changes)),
  banks: (country: string) => request<Bank[]>(`/api/finance/banks${query({ country })}`),
  connect: (bank: string, country: string, max_seconds: number | null, link_id?: string) =>
    request<{ url: string }>('/api/finance/connect', json('POST', { bank, country, max_seconds, link_id })),
  connectToken: (provider: string, token: string) =>
    request<Synced & { id: string }>(`/api/finance/banks/${provider}/token`, json('POST', { token })),
  startBank: (provider: string, b: { client_id: string; client_secret: string; redirect: string; link_id?: string }) =>
    request<{ url: string }>(`/api/finance/banks/${provider}/start`, json('POST', b)),
  finishBank: (provider: string, state: string, code: string) =>
    request<Synced & { id: string }>(`/api/finance/banks/${provider}/finish`, json('POST', { state, code })),
  sortPlace: (u: Unsure, category: string) =>
    request<{ merchant: string; moved: number }>('/api/finance/places', json('POST', { merchant: u.merchant, transaction_id: u.transaction_id, category })),
  syncLink: (id: string) => request<Synced>(`/api/finance/links/${id}/sync`, { method: 'POST' }),
  disconnect: (id: string) => request<void>(`/api/finance/links/${id}`, { method: 'DELETE' }),
}
