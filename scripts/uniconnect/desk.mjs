// Start the actual service on an isolated in-memory DB. Only send secrets over the parent pipe.
import {once} from "node:events"
import {pathToFileURL} from "node:url"
const {makeApp} = await import(pathToFileURL(process.argv[2]))
const app = makeApp(":memory:")
if (process.env.UE_ENTERPRISE_LAB === "1") app.locals.mobileCodeGenerator = () => "123456"
const server = app.listen(0, "127.0.0.1")
await once(server, "listening")
process.stdin.on("end", () => process.exit(0))
process.stdin.resume()
process.stdout.write(JSON.stringify({port:server.address().port,accounts:app.locals.initial})+"\n")
