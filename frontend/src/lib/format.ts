export const rupees = (amount: number) => `₹${amount.toLocaleString('en-IN')}`

export const clockTime = (iso: string) =>
  new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata' })
