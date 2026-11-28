// Camino del dato de un fallo demostrado: desde request.args.get, en la función del
// fichero y línea del hallazgo, hasta requests.get. Una línea por paso, separada por tabuladores.
// Lo llama grafo.py:  joern --script camino.sc --param cpgFile=… --param fichero=ssrf.py --param linea=61
@main def exec(cpgFile: String, fichero: String, linea: Int) = {
  importCpg(cpgFile)
  import io.shiftleft.codepropertygraph.generated.nodes._

  def sitio(n: AstNode): String = {
    val f = n match { case c: CfgNode => c.method.filename; case _ => "?" }
    s"$f:${n.propertiesMap.getOrDefault("LINE_NUMBER", -1)}"
  }
  def metodo(n: AstNode): String = n match { case c: CfgNode => c.method.name; case _ => "?" }
  def codigo(n: AstNode): String = n.propertiesMap.getOrDefault("CODE", "").toString.replace("\n", " ")
  def fin(m: Method): Int = m.propertiesMap.getOrDefault("LINE_NUMBER_END", "-1").toString.toInt

  // la función del hallazgo: la del fichero que contiene esa línea (o la más cercana)
  val funciones = cpg.method.filename(fichero).filter(m => !m.isExternal && !m.name.startsWith("<")).l
  val dentro = funciones.filter(m => m.lineNumber.exists(_ <= linea) && fin(m) >= linea)
  val funcion = (if (dentro.nonEmpty) dentro else funciones.sortBy(m => math.abs(m.lineNumber.getOrElse(0) - linea))).headOption

  funcion match {
    case None => println(s"CANDIDATO\t$fichero:$linea\t-\tsin función en el grafo")
    case Some(f) =>
      println(s"CANDIDATO\t$fichero:$linea\t${f.filename}:${f.lineNumber.getOrElse(-1)}-${fin(f)}\t${f.name}")
      def fuentes = cpg.method.name(f.name).call.methodFullName("flask.py:<module>.request.<member>\\(args\\).get")
      def sumideros = cpg.call.methodFullName("requests.py:<module>.get").argument(1)
      val flujos = sumideros.reachableByFlows(fuentes).l
      println(s"FLUJOS\t${flujos.size}")
      flujos.zipWithIndex.foreach { case (fl, i) =>
        println(s"FLUJO\t${i + 1}\t${sitio(fl.elements.head)}\t${sitio(fl.elements.last)}\t${fl.elements.size}")
        fl.elements.foreach(e => println(s"PASO\t${i + 1}\t${sitio(e)}\t${e.label}\t${metodo(e)}\t${codigo(e).take(70)}"))
      }
  }
}
