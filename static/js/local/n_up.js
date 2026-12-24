// Several pages a sheet, and booklets, in the browser: app/actions/n_up.py
// and app/actions/booklet.py.
const LocalNUp = {
  DEFAULTS: { per_sheet: 2 , size: "a4" , margin: 5 , border: false },
  GRIDS: { 2: [ 2 , 1 , true ] , 4: [ 2 , 2 , false ] , 6: [ 3 , 2 , true ] , 8: [ 4 , 2 , true ] , 9: [ 3 , 3 , false ] , 16: [ 4 , 4 , false ] },
  SMALLEST: 9,
  KEPT: [ "/Type" , "/Pages" , "/Version" , "/Extensions" , "/Metadata" , "/OCProperties" , "/OutputIntents" , "/Lang" ],

  asForm( pdf , index ) {
    const ref = pdf.pageRefs[ index ];
    const data = WmDocument.prototype.pageData.call( { pdf } , index );
    if ( data === null ) throw new Error( "damaged" );
    const dict = { "/Type": "/XObject" , "/Subtype": "/Form" , "/BBox": LocalDrawing.boxOf( pdf , ref ) , "/Resources": pdf.inherited( ref , "/Resources" ) || {} };
    const group = pdf.raw( ref , "/Group" );
    if ( group !== null ) dict[ "/Group" ] = group;
    return LocalDrawing.streamWith( pdf , data , dict );
  },

  // n_up.lay_out. sheets are lists of page numbers from 0, null for a place
  // left empty.
  layOut( pdf , sheets , paper , across , down , margin , border , hooks ) {
    const cell = [ paper[ 0 ] / across , paper[ 1 ] / down ];
    const room = [ cell[ 0 ] - 2 * margin , cell[ 1 ] - 2 * margin ];
    if ( Math.min( ...room ) < this.SMALLEST ) throw new Error( "margins_too_big" );
    const made = sheets.map( ( sheet , done ) => {
      const forms = {};
      const content = [];
      sheet.forEach( ( number , place ) => {
        if ( number === null ) return;
        const ref = pdf.pageRefs[ number ];
        const [ width , height ] = LocalDrawing.seenSize( pdf , ref );
        const scale = Math.min( room[ 0 ] / width , room[ 1 ] / height );
        const x = place % across * cell[ 0 ] + ( cell[ 0 ] - width * scale ) / 2;
        const y = paper[ 1 ] - ( Math.floor( place / across ) + 1 ) * cell[ 1 ] + ( cell[ 1 ] - height * scale ) / 2;
        forms[ "/P" + place ] = this.asForm( pdf , number );
        content.push( "q " + scale.toFixed( 6 ) + " 0 0 " + scale.toFixed( 6 ) + " " + LocalDrawing.numbers( x , y ) + " cm "
          + LocalDrawing.numbers( ...LocalDrawing.toSeen( pdf , ref ) ) + " cm /P" + place + " Do Q" );
        if ( border ) content.push( "q 0.5 w 0.5 G " + LocalDrawing.numbers( x , y , width * scale , height * scale ) + " re S Q" );
      } );
      hooks.progress( ( done + 1 ) / sheets.length * 0.8 , "" );
      return pdf.add( { "/Type": "/Page" , "/MediaBox": [ 0 , 0 , ...paper ] , "/Resources": { "/XObject": forms } , "/Contents": LocalDrawing.stream( pdf , content.join( "\n" ) ) } );
    } );
    LocalDrawing.setPages( pdf , made );
    const root = LocalDrawing.root( pdf );
    for ( const key of Object.keys( root ) ) if ( !this.KEPT.includes( key ) ) delete root[ key ];
    pdf.touch( root );
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const pdf = LocalText.load( qpdf , source );
    const pageCount = pdf.pageRefs.length;
    let [ across , down , lying ] = this.GRIDS[ options.per_sheet ];
    const [ width , height ] = LocalDrawing.seenSize( pdf , pdf.pageRefs[ 0 ] );
    if ( width > height ) [ across , down , lying ] = [ down , across , !lying ];
    const [ short , tall ] = LocalDrawing.PAPER[ options.size ];
    const sheets = [];
    for ( let at = 0 ; at < pageCount ; at += options.per_sheet ) sheets.push( Array.from( { length: Math.min( options.per_sheet , pageCount - at ) } , ( _ , index ) => at + index ) );
    this.layOut( pdf , sheets , lying ? [ tall , short ] : [ short , tall ] , across , down , options.margin * LocalDrawing.MM , options.border , hooks );
    return { pages: pageCount , sheets: await LocalDrawing.save( qpdf , pdf , source , work , hooks , sourceName , options.per_sheet + " per sheet" ) };
  },
};

const LocalBooklet = {
  DEFAULTS: { size: "a4" , margin: 5 , right_to_left: false },

  sides( pageCount , rightToLeft ) {
    const whole = Math.ceil( pageCount / 4 ) * 4;
    const pairs = [];
    for ( let at = 0 ; at < whole / 2 ; at += 2 ) pairs.push( [ whole - 1 - at , at ] , [ at + 1 , whole - 2 - at ] );
    return pairs.map( ( pair ) => ( rightToLeft ? pair.reverse() : pair ).map( ( page ) => page < pageCount ? page : null ) );
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    options = Object.assign( {} , this.DEFAULTS , options );
    hooks.progress( 0 , "" );
    const pdf = LocalText.load( qpdf , source );
    const pageCount = pdf.pageRefs.length;
    const [ short , tall ] = LocalDrawing.PAPER[ options.size ];
    LocalNUp.layOut( pdf , this.sides( pageCount , options.right_to_left ) , [ tall , short ] , 2 , 1 , options.margin * LocalDrawing.MM , false , hooks );
    return { pages: pageCount , sheets: await LocalDrawing.save( qpdf , pdf , source , work , hooks , sourceName , "booklet" ) / 2 };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalNUp , LocalBooklet };
