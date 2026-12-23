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

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2">
        <DietField diet={profile.diet} onChange={(diet) => { set({ diet }) }} />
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

      <AllergyFields allergens={profile.allergens} onChange={(allergens) => { set({ allergens }) }} />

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

function DietField({ diet, onChange }: { diet: Diet; onChange: (diet: Diet) => void }) {
  return (
    <Field label="I eat">
      <select
        className={inputClass}
        value={diet}
        onChange={(e) => {
          onChange(e.target.value as Diet)
        }}
      >
        {Object.entries(DIETS).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>
    </Field>
  )
}

function AllergyFields({ allergens, onChange }: { allergens: Allergen[]; onChange: (allergens: Allergen[]) => void }) {
  const toggle = (allergen: Allergen) => {
    onChange(allergens.includes(allergen) ? allergens.filter((a) => a !== allergen) : [...allergens, allergen])
  }
  return (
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
              checked={allergens.includes(value)}
              onChange={() => {
                toggle(value)
              }}
            />
            {label}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

interface EatingFieldsProps {
  diet: Diet
  allergens: Allergen[]
  onDiet: (diet: Diet) => void
  onAllergens: (allergens: Allergen[]) => void
}

/** Only what a friend in a group order needs to say. */
export function EatingFields({ diet, allergens, onDiet, onAllergens }: EatingFieldsProps) {
  return (
    <>
      <DietField diet={diet} onChange={onDiet} />
      <AllergyFields allergens={allergens} onChange={onAllergens} />
    </>
  )
}
