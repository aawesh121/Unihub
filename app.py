from flask import Flask, render_template, session, redirect

app = Flask(__name__)
app.secret_key = "dev-key"

@app.route("/")
def home():
    return render_template("base.html")

@app.route("/as/<role>")
def fake_login(role):
    session["user_id"] = 1
    session["role"] = role
    session["name"] = "Test " + role.title()
    return redirect("/")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

if __name__ == "__main__":
    app.run(debug=True)