# syntax=docker/dockerfile:1
# Development image for docker-compose. Production is built and hosted by Vercel (see README),
# so there is deliberately no production stage here.
FROM node:22-alpine AS dev
ENV NODE_ENV=development
WORKDIR /app
RUN chown node:node /app
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci
COPY --chown=node:node . .
EXPOSE 5173
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
