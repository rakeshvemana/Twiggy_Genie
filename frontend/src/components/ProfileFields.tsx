import { ALLERGENS, CITIES, DIETS, type Allergen, type Diet, type Profile } from '../types/shop'
import { Field, inputClass } from './ui'

interface ProfileFieldsProps {
  profile: Profile
  onChange: (profile: Profile) => void
}

/** The part of the forms that both signup and the profile screen need. */
export function ProfileFields({ profile, onChange }: ProfileFieldsProps) {
  const set = (changes: Partial<Profile>) => {
    onChange({ ...profile, ...changes })
  }
  const toggle = (allergen: Allergen) => {
    const has = profile.allergens.includes(allergen)
    set({ allergens: has ? profile.allergens.filter((a) => a !== allergen) : [...profile.allergens, allergen] })
  }

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="I eat">
          <select
            className={inputClass}
            value={profile.diet}
            onChange={(e) => {
              set({ diet: e.target.value as Diet })
            }}
          >
            {Object.entries(DIETS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="City">
          <select
            className={inputClass}
            value={profile.city}
            onChange={(e) => {
              // Exact coordinates belong to the old city.
              set({ city: e.target.value, lat: null, lng: null })
            }}
          >
            {CITIES.map((city) => (
              <option key={city}>{city}</option>
            ))}
          </select>
        </Field>
      </div>

      <fieldset>
        <legend className="text-sm font-medium text-stone-800">Allergies</legend>
        <div className="mt-2 flex flex-wrap gap-2">
          {(Object.entries(ALLERGENS) as [Allergen, string][]).map(([value, label]) => (
            <label
              key={value}
              className="cursor-pointer rounded-full px-3 py-1.5 text-sm ring-1 ring-inset ring-stone-300 select-none has-checked:bg-orange-700 has-checked:text-white has-checked:ring-orange-700 has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-orange-700"
            >
              <input
                type="checkbox"
                className="sr-only"
                checked={profile.allergens.includes(value)}
                onChange={() => {
                  toggle(value)
                }}
              />
              {label}
            </label>
          ))}
        </div>
      </fieldset>

      <Field label="Delivery address" hint="Delivery times are measured from the city centre.">
        <input
          className={inputClass}
          maxLength={300}
          autoComplete="street-address"
          value={profile.address ?? ''}
          onChange={(e) => {
            set({ address: e.target.value || null })
          }}
        />
      </Field>

      <Field label="Usual budget per order (₹)" hint="Leave empty for no limit. Genie asks you before going over it.">
        <input
          className={inputClass}
          type="number"
          inputMode="numeric"
          min={1}
          max={1_000_000}
          step={1}
          value={profile.default_budget ?? ''}
          onChange={(e) => {
            set({ default_budget: e.target.value ? Number(e.target.value) : null })
          }}
        />
      </Field>
    </>
  )
}
