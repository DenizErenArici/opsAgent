import '@testing-library/jest-dom/vitest'
import '../i18n'
import tr from '../locales/tr.json'

// Tanıtım turları ilk girişte kendiliğinden açılır; testlerdeki kullanıcı (id 1) hepsini görmüş sayılır (tour.test.tsx siler).
for (const name of Object.keys(tr.tour.steps)) localStorage.setItem(`tour:${name}:1`, '1')
// Testing Library her testten sonra DOM'u temizler (globals: true ile afterEach'i bulur).
