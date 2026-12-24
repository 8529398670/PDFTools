// Page numbers, headers and footers, in the browser: app/actions/page_numbers.py.
const LocalPageNumbers = {
  DEFAULTS: { text: "{page}" , position: "bottom-center" , start: 1 , size: 10 , margin: 10 , pages: "all" },
  FONT: "Helvetica",

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    if ( !options.text.trim() ) throw new Error( "words_needed" );
    const margin = options.margin * LocalDrawing.MM;
    const [ up , side ] = options.position.split( "-" );
    const pdf = LocalDrawing.open( qpdf , source );
    const chosen = LocalPages.parse( options.pages , pdf.pageRefs.length );
    const font = LocalDrawing.standardFont( pdf , this.FONT );
    const last = String( options.start + chosen.length - 1 );
    chosen.forEach( ( index , done ) => {
      const ref = pdf.pageRefs[ index ];
      const data = LocalDrawing.encode( options.text.replaceAll( "{pages}" , last ).replaceAll( "{page}" , String( options.start + done ) ) );
      const [ width , height ] = LocalDrawing.seenSize( pdf , ref );
      const wide = LocalDrawing.textWidth( data , this.FONT ) * options.size;
      const x = { left: margin , center: ( width - wide ) / 2 , right: width - margin - wide }[ side ];
      const y = up === "bottom" ? margin : height - margin - options.size * 0.72;
      const name = LocalDrawing.addResource( pdf , ref , "/Font" , "PtF" , font );
      LocalDrawing.wrap( pdf , ref , "" , "q " + LocalDrawing.numbers( ...LocalDrawing.fromSeen( pdf , ref ) ) + " cm BT 0 g " + name + " " + options.size.toFixed( 3 )
        + " Tf " + LocalDrawing.numbers( x , y ) + " Td <" + LocalDrawing.hex( data ) + "> Tj ET Q" );
    } );
    await LocalDrawing.save( qpdf , pdf , source , work , hooks , sourceName , "numbered" );
    return { pages: chosen.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalPageNumbers };
