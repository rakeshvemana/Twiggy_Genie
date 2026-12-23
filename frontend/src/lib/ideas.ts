/** Requests to start from, matched to the time of day on the user's device. */
export function ideasFor(hour: number): string[] {
  const now =
    hour >= 5 && hour < 11
      ? ['Idli sambar for breakfast', 'A masala dosa, within 30 minutes', 'A light breakfast under ₹250']
      : hour >= 11 && hour < 16
        ? ['A light lunch', 'Lunch under ₹300, within 30 minutes', 'Fried rice, not too spicy']
        : hour >= 16 && hour < 19
          ? ['A quick evening snack under ₹200', 'Something spicy to snack on', 'A dessert under ₹150']
          : hour >= 19 && hour < 23
            ? ['Something spicy under ₹300, within 30 minutes', 'Dinner for two under ₹600', 'A dessert under ₹150']
            : ['A late snack, within 30 minutes', 'Something light and mild', 'A dessert under ₹150']
  return [...now, 'My usual']
}
