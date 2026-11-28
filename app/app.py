from flask import Flask
import sqli
import ssrf
import enlaces

app = Flask(__name__)
app.register_blueprint(sqli.bp)
app.register_blueprint(ssrf.bp)
app.register_blueprint(enlaces.bp)

if __name__ == "__main__":
    app.run(port=5000)
