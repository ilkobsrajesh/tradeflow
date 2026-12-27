FROM golang:1.27.5-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY *.go ./
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/matching .

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/matching /matching
USER nonroot
ENTRYPOINT ["/matching"]
