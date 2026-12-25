# For laptop use only. The live site is built and served by Netlify.
FROM node:22-alpine
WORKDIR /srv

# Run as a normal user, not root. Vite needs to write small temporary files here.
RUN chown node:node /srv
USER node

COPY --chown=node:node package.json package-lock.json ./
RUN npm ci
COPY --chown=node:node . .

EXPOSE 5173
CMD ["npm", "run", "dev"]
