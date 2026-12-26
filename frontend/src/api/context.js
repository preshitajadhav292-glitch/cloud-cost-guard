import { createContext, useContext } from 'react'

import * as client from './client.js'

// The dashboard asks here for its data. The live demo puts a pretend server in this place.
export const Api = createContext(client)
export const useApi = () => useContext(Api)
